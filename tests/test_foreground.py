import logging

import psutil
import pytest

from app.tracker import foreground


@pytest.fixture
def windows(monkeypatch):
    """Fake the Windows calls: window handle, (thread id, pid) and process lookup."""

    def _set(hwnd=10, thread_pid=(20, 30), process=None):
        monkeypatch.setattr(foreground.win32gui, "GetForegroundWindow", lambda: hwnd)
        monkeypatch.setattr(
            foreground.win32process, "GetWindowThreadProcessId", lambda _: thread_pid
        )
        monkeypatch.setattr(foreground.psutil, "Process", process or _unexpected)

    return _set


def _unexpected(pid):
    raise AssertionError("process lookup was not expected")


class FakeProcess:
    def __init__(self, pid):
        assert pid == 30

    def name(self):
        return "chrome.exe"


def test_returns_process_name(windows):
    windows(process=FakeProcess)
    assert foreground.get_foreground_process_name() == "chrome.exe"


def test_no_foreground_window(windows):
    windows(hwnd=0)
    assert foreground.get_foreground_process_name() is None


def test_window_closed_before_pid_lookup(windows):
    # Windows 11 returns thread id 0 and an arbitrary pid for a window that is gone.
    windows(thread_pid=(0, -1535393248))
    assert foreground.get_foreground_process_name() is None


@pytest.mark.parametrize("error", [psutil.NoSuchProcess, psutil.AccessDenied])
def test_unreadable_process_is_logged_at_debug_level(windows, caplog, error):
    def fail(pid):
        raise error(pid)

    windows(process=fail)
    with caplog.at_level(logging.DEBUG):
        assert foreground.get_foreground_process_name() is None
    assert [record.levelno for record in caplog.records] == [logging.DEBUG]
