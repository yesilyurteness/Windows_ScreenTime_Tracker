import logging

import psutil
import pytest

from app.tracker import audio

WINDOW_PID, AUDIO_PID, SPOTIFY_PID, GONE_PID = 10, 20, 30, 40
NAMES = {WINDOW_PID: "chrome.exe", AUDIO_PID: "chrome.exe", SPOTIFY_PID: "Spotify.exe"}


class FakeSession:
    """Session control, its extended interface and its peak meter in one object."""

    def __init__(self, pid, peak):
        self.pid, self.peak = pid, peak

    def QueryInterface(self, _):
        return self

    def GetProcessId(self):
        return self.pid

    def GetPeakValue(self):
        return self.peak


class FakeEndpoint:
    """An output device together with its session manager and session list."""

    def __init__(self, sessions, muted=False):
        self.sessions, self.muted = sessions, muted

    def Activate(self, *_):
        return self

    def QueryInterface(self, _):
        return self

    def GetMute(self):
        return self.muted

    def GetSessionEnumerator(self):
        return self

    def GetCount(self):
        return len(self.sessions)

    def GetSession(self, index):
        return self.sessions[index]


class FakeEnumerator:
    def __init__(self, endpoints):
        self.endpoints = endpoints

    def EnumAudioEndpoints(self, data_flow, state):
        assert (data_flow, state) == (0, 1)  # Output devices that are active.
        return self

    def GetCount(self):
        return len(self.endpoints)

    def Item(self, index):
        return self.endpoints[index]


class FakeProcess:
    def __init__(self, pid):
        if pid not in NAMES:
            raise psutil.NoSuchProcess(pid)
        self.pid = pid

    def name(self):
        return NAMES[self.pid]


@pytest.fixture
def endpoints(monkeypatch):
    def _set(*found):
        monkeypatch.setattr(
            audio.AudioUtilities, "GetDeviceEnumerator", lambda: FakeEnumerator(found)
        )
        monkeypatch.setattr(audio.psutil, "Process", FakeProcess)

    return _set


def test_matches_by_name_when_another_process_plays_the_sound(endpoints):
    # Chrome's window (WINDOW_PID) has no session. A helper process plays the sound.
    endpoints(FakeEndpoint([FakeSession(AUDIO_PID, 0.2)]))
    assert audio.is_process_audible("chrome.exe") is True


def test_name_comparison_ignores_case(endpoints):
    endpoints(FakeEndpoint([FakeSession(AUDIO_PID, 0.2)]))
    assert audio.is_process_audible("Chrome.EXE") is True


def test_paused_playback_is_not_audible(endpoints):
    # A paused video keeps its session active for several seconds, but the peak is 0.
    endpoints(FakeEndpoint([FakeSession(AUDIO_PID, 0.0)]))
    assert audio.is_process_audible("chrome.exe") is False


def test_sound_of_another_application_does_not_count(endpoints):
    endpoints(FakeEndpoint([FakeSession(SPOTIFY_PID, 0.9), FakeSession(AUDIO_PID, 0.0)]))
    assert audio.is_process_audible("chrome.exe") is False


def test_all_output_devices_are_checked(endpoints):
    endpoints(FakeEndpoint([]), FakeEndpoint([FakeSession(AUDIO_PID, 0.2)]))
    assert audio.is_process_audible("chrome.exe") is True


def test_muted_output_device_still_counts(endpoints):
    endpoints(FakeEndpoint([FakeSession(AUDIO_PID, 0.2)], muted=True))
    assert audio.is_process_audible("chrome.exe") is True


def test_process_that_ended_does_not_hide_other_sessions(endpoints):
    endpoints(FakeEndpoint([FakeSession(GONE_PID, 0.5), FakeSession(AUDIO_PID, 0.2)]))
    assert audio.is_process_audible("chrome.exe") is True


def test_no_output_device(endpoints):
    endpoints()
    assert audio.is_process_audible("chrome.exe") is False


def test_unknown_process_is_not_queried(monkeypatch):
    monkeypatch.setattr(
        audio.AudioUtilities, "GetDeviceEnumerator", lambda: pytest.fail("audio was queried")
    )
    assert audio.is_process_audible(None) is False


@pytest.mark.parametrize("error", [audio.COMError(-1, "failed", None), OSError(), ValueError()])
def test_audio_error_returns_false_and_is_logged_at_debug_level(monkeypatch, caplog, error):
    def fail():
        raise error

    monkeypatch.setattr(audio.AudioUtilities, "GetDeviceEnumerator", fail)
    with caplog.at_level(logging.DEBUG):
        assert audio.is_process_audible("chrome.exe") is False
    assert [record.levelno for record in caplog.records] == [logging.DEBUG]
