import logging
from datetime import datetime, timedelta, timezone

import pytest

import run
from app.database import repository
from app.database.connection import open_database
from app.tracker import audio, engine
from app.tracker.intervals import Interval
from app.utils.config import Config

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def config(tmp_path):
    return Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def stored(config):
    """Read all stored intervals as (process, activity, seconds, status)."""

    def _stored():
        db = open_database(config.data_dir)
        with db.connect() as connection:
            found = repository.read_intervals(
                connection, T0 - timedelta(days=1), T0 + timedelta(days=1)
            )
        db.dispose()
        return [(i.process_name, i.activity_type, i.duration_seconds, i.status) for i in found]

    return _stored


@pytest.fixture
def script(monkeypatch, caplog):
    """Play a list of foreground processes, one per second. An exception ends the script.

    idle(second) is the time since the last input. audible(process, second) tells whether
    that process plays sound.
    """
    caplog.set_level(logging.DEBUG)

    def _script(
        steps,
        stop=KeyboardInterrupt,
        start=0,
        idle=lambda second: 0.0,
        audible=lambda process, second: False,
    ):
        seconds = start
        steps = iter(steps)

        def sleep(duration):
            nonlocal seconds
            seconds += duration

        def process_name():
            try:
                return next(steps)
            except StopIteration:
                raise stop from None

        monkeypatch.setattr(engine, "get_foreground_process_name", process_name)
        monkeypatch.setattr(engine, "get_idle_seconds", lambda: idle(seconds))
        monkeypatch.setattr(engine, "is_process_audible", lambda name: audible(name, seconds))
        monkeypatch.setattr(engine, "utc_now", lambda: T0 + timedelta(seconds=seconds))
        monkeypatch.setattr(engine.time, "monotonic", lambda: float(seconds))
        monkeypatch.setattr(engine.time, "sleep", sleep)

    return _script


def interval_lines(caplog):
    return [r.getMessage() for r in caplog.records if " | " in r.getMessage()]


def test_format_interval_uses_local_time():
    start = datetime(2026, 1, 5, 14, 3, 5).astimezone()
    end = datetime(2026, 1, 5, 14, 10, 22).astimezone()
    interval = Interval(
        "chrome.exe", "active", start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    )
    assert engine.format_interval(interval) == (
        "chrome.exe | active | 2026-01-05 14:03:05 - 14:10:22 | 437.0s"
    )


def test_format_interval_without_process():
    interval = Interval(None, "passive", T0, T0 + timedelta(seconds=90))
    assert engine.format_interval(interval).startswith("- | passive | ")


def test_ctrl_c_after_gap_writes_open_and_passive_interval(
    script, caplog, monkeypatch, config, stored
):
    script(["chrome.exe", "chrome.exe"])
    # The last sleep takes 100 seconds, as if the computer had slept.
    sleep, durations = engine.time.sleep, iter([1, 100])
    monkeypatch.setattr(engine.time, "sleep", lambda _: sleep(next(durations)))
    assert engine.run_tracker(config) == 0
    chrome, passive = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 1.0s")
    assert passive.startswith("- | passive") and passive.endswith("| 100.0s")
    assert stored() == [
        ("chrome.exe", "active", 1, "closed"),
        (None, "passive", 100, "closed"),
    ]


def test_ctrl_c_writes_open_interval_and_returns_zero(script, caplog, config, stored):
    script(["chrome.exe", "chrome.exe", "Code.exe"])
    assert engine.run_tracker(config) == 0
    chrome, code = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 2.0s")
    assert code.startswith("Code.exe | active") and code.endswith("| 1.0s")
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert stored() == [
        ("chrome.exe", "active", 2, "closed"),
        ("Code.exe", "active", 1, "closed"),
    ]


def test_unexpected_error_is_logged_with_traceback_and_returns_nonzero(
    script, caplog, config, stored
):
    script(["chrome.exe", "chrome.exe"], stop=RuntimeError("boom"))
    assert engine.run_tracker(config) == 1
    (line,) = interval_lines(caplog)
    assert line.startswith("chrome.exe | active") and line.endswith("| 2.0s")
    (error,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert error.exc_info[0] is RuntimeError
    assert stored() == [("chrome.exe", "active", 2, "closed")]


def test_interval_lines_are_debug_only(script, caplog, config):
    script(["chrome.exe", "Code.exe", "Code.exe"])
    engine.run_tracker(config)
    levels = {r.levelno for r in caplog.records if " | " in r.getMessage()}
    assert levels == {logging.DEBUG}


def test_restart_keeps_previous_records(script, config, stored):
    script(["chrome.exe", "chrome.exe"])
    engine.run_tracker(config)
    script(["Code.exe", "Code.exe"], start=100)
    engine.run_tracker(config)
    assert stored() == [
        ("chrome.exe", "active", 2, "closed"),
        ("Code.exe", "active", 2, "closed"),
    ]


def test_open_row_of_a_crashed_tracker_is_estimated(script, caplog, config, stored):
    crashed = Interval("chrome.exe", "active", T0, T0 + timedelta(seconds=60))
    db = open_database(config.data_dir)
    with db.begin() as connection:
        row_id = repository.open_interval(connection, crashed)
        repository.checkpoint_interval(connection, row_id, crashed)
    db.dispose()

    script(["Code.exe", "Code.exe"], start=100)
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 60, "estimated"),
        ("Code.exe", "active", 2, "closed"),
    ]
    assert "1 open interval(s)" in caplog.text


def test_write_error_stops_the_tracker_and_retries_once(
    script, caplog, config, stored, monkeypatch
):
    script(["chrome.exe", "chrome.exe", "Code.exe", "Code.exe"])
    write, failures = repository.open_interval, iter([False, True])

    def fail_once(*args):
        if next(failures):
            raise RuntimeError("disk full")
        return write(*args)

    monkeypatch.setattr(repository, "open_interval", fail_once)
    assert engine.run_tracker(config) == 1
    assert "disk full" in caplog.text
    # Code.exe was seen in one sample only, so its interval has no duration.
    assert stored() == [("chrome.exe", "active", 2, "closed")]


def test_failed_final_write_returns_nonzero_after_ctrl_c(
    script, caplog, config, stored, monkeypatch
):
    script(["chrome.exe", "chrome.exe"])

    def fail(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repository, "close_interval", fail)
    assert engine.run_tracker(config) == 1
    assert "could not be saved" in caplog.text
    assert stored() == [("chrome.exe", "active", 0, "open")]


def test_unusable_data_folder_is_logged_without_its_path(script, caplog, config):
    config.data_dir.write_text("a file, not a folder")
    script([])
    assert engine.run_tracker(config) == 1
    assert "Cannot open the database" in caplog.text
    assert config.data_dir.parent.name not in caplog.text


def test_playback_without_input_stays_active(script, config, stored):
    script(["chrome.exe"] * 200, idle=float, audible=lambda process, second: True)
    engine.run_tracker(config)
    assert stored() == [("chrome.exe", "active", 200, "closed")]


def test_idle_starts_when_the_sound_ended(script, config, stored):
    # The last input was at second 0 and the video ended at second 100.
    script(["chrome.exe"] * 170, idle=float, audible=lambda process, second: second <= 100)
    engine.run_tracker(config)
    assert stored() == [
        ("chrome.exe", "active", 100, "closed"),
        ("chrome.exe", "idle", 70, "closed"),
    ]


def test_background_sound_does_not_prevent_idle(script, config, stored):
    script(
        ["Code.exe"] * 90,
        idle=lambda second: max(0.0, second - 10),
        audible=lambda process, second: process == "Spotify.exe",
    )
    engine.run_tracker(config)
    assert stored() == [
        ("Code.exe", "active", 10, "closed"),
        ("Code.exe", "idle", 80, "closed"),
    ]


def test_audio_error_does_not_stop_the_tracker(script, config, stored, monkeypatch):
    def fail():
        raise OSError("no audio service")

    script(["chrome.exe"] * 90, idle=lambda second: max(0.0, second - 10))
    monkeypatch.setattr(engine, "is_process_audible", audio.is_process_audible)
    monkeypatch.setattr(audio.AudioUtilities, "GetDeviceEnumerator", fail)
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 10, "closed"),
        ("chrome.exe", "idle", 80, "closed"),
    ]


def test_probe_prints_raw_samples_until_ctrl_c(script, capsys, caplog):
    script(["chrome.exe", None], audible=lambda process, second: process == "chrome.exe")
    assert engine.run_probe() == 0
    assert capsys.readouterr().out.splitlines() == [
        "process_name=chrome.exe idle_seconds=0.0 audible=True",
        "process_name=None idle_seconds=0.0 audible=False",
    ]
    assert caplog.records == []


@pytest.mark.parametrize("exit_code", [0, 1])
def test_main_returns_tracker_exit_code(monkeypatch, exit_code):
    monkeypatch.setattr(run, "setup_logging", lambda log_dir, verbose: None)
    monkeypatch.setattr(run, "run_tracker", lambda config: exit_code)
    assert run.main([]) == exit_code


def test_main_probe_does_not_start_tracker(monkeypatch):
    monkeypatch.setattr(run, "run_probe", lambda: 0)
    monkeypatch.setattr(run, "run_tracker", lambda config: pytest.fail("tracker started"))
    assert run.main(["--probe"]) == 0


def test_main_passes_verbose_to_logging(monkeypatch):
    seen = []
    monkeypatch.setattr(run, "setup_logging", lambda log_dir, verbose: seen.append(verbose))
    monkeypatch.setattr(run, "run_tracker", lambda config: 0)
    run.main([])
    run.main(["--verbose"])
    assert seen == [False, True]
