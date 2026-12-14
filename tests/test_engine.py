import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run
from app.tracker import engine
from app.tracker.intervals import Interval
from app.utils.config import Config

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
CONFIG = Config(1, 60, "127.0.0.1", Path("unused"), Path("unused"))


@pytest.fixture
def script(monkeypatch, caplog):
    """Play a list of foreground processes, one per second. An exception ends the script."""
    caplog.set_level(logging.INFO)

    def _script(steps, stop=KeyboardInterrupt):
        seconds = 0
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
        monkeypatch.setattr(engine, "get_idle_seconds", lambda: 0.0)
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


def test_ctrl_c_after_gap_writes_open_and_passive_interval(script, caplog, monkeypatch):
    script(["chrome.exe", "chrome.exe"])
    # The last sleep takes 100 seconds, as if the computer had slept.
    sleep, durations = engine.time.sleep, iter([1, 100])
    monkeypatch.setattr(engine.time, "sleep", lambda _: sleep(next(durations)))
    assert engine.run_tracker(CONFIG) == 0
    chrome, passive = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 1.0s")
    assert passive.startswith("- | passive") and passive.endswith("| 100.0s")


def test_ctrl_c_writes_open_interval_and_returns_zero(script, caplog):
    script(["chrome.exe", "chrome.exe", "Code.exe"])
    assert engine.run_tracker(CONFIG) == 0
    chrome, code = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 2.0s")
    assert code.startswith("Code.exe | active") and code.endswith("| 1.0s")
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_unexpected_error_is_logged_with_traceback_and_returns_nonzero(script, caplog):
    script(["chrome.exe", "chrome.exe"], stop=RuntimeError("boom"))
    assert engine.run_tracker(CONFIG) == 1
    (line,) = interval_lines(caplog)
    assert line.startswith("chrome.exe | active") and line.endswith("| 2.0s")
    (error,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert error.exc_info[0] is RuntimeError


def test_probe_prints_raw_samples_until_ctrl_c(script, capsys, caplog):
    script(["chrome.exe", None])
    assert engine.run_probe() == 0
    assert capsys.readouterr().out.splitlines() == [
        "process_name=chrome.exe idle_seconds=0.0",
        "process_name=None idle_seconds=0.0",
    ]
    assert caplog.records == []


@pytest.mark.parametrize("exit_code", [0, 1])
def test_main_returns_tracker_exit_code(monkeypatch, exit_code):
    monkeypatch.setattr(run, "setup_logging", lambda log_dir: None)
    monkeypatch.setattr(run, "run_tracker", lambda config: exit_code)
    assert run.main([]) == exit_code


def test_main_probe_does_not_start_tracker(monkeypatch):
    monkeypatch.setattr(run, "run_probe", lambda: 0)
    monkeypatch.setattr(run, "run_tracker", lambda config: pytest.fail("tracker started"))
    assert run.main(["--probe"]) == 0
