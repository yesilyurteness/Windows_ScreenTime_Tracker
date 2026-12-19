import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run
from app.database import repository
from app.database.connection import open_database
from app.tracker import instance
from app.tracker.instance import StopResult, StopSignal
from app.tracker.intervals import Interval
from app.utils import autostart
from app.utils.autostart import AutostartTask
from app.utils.config import Config, ConfigError

PROJECT = Path(__file__).resolve().parent.parent
T0 = datetime(2026, 1, 5, 9, 0).astimezone(timezone.utc)


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")
    monkeypatch.setattr(run, "load_config", lambda path: config)
    monkeypatch.setattr(run, "DEFAULT_LOG_DIR", tmp_path / "default-logs")
    monkeypatch.setattr(autostart, "read_task", lambda: None)
    return config


@pytest.fixture
def no_console(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)


@pytest.fixture(autouse=True)
def restore_root_logger():
    import logging

    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers[:] = []
    yield
    for handler in root.handlers:
        handler.close()
    root.handlers[:], _ = handlers, root.setLevel(level)


def log_text(folder):
    return "".join(file.read_text(encoding="utf-8") for file in folder.glob("*.log"))


def test_second_tracker_ends_with_zero(config, monkeypatch):
    monkeypatch.setattr(run.Instance, "acquire", lambda: None)
    monkeypatch.setattr(run, "run_tracker", lambda *_, **__: pytest.fail("second tracker"))
    assert run.main([]) == 0
    assert "INFO" in log_text(config.log_dir) and "already running" in log_text(config.log_dir)


@pytest.mark.parametrize("mode", ["--summary", "--sessions", "--import-events", "--status"])
def test_other_commands_do_not_need_the_instance(config, monkeypatch, mode):
    monkeypatch.setattr(run.Instance, "acquire", lambda: pytest.fail("instance used"))
    monkeypatch.setattr(run, "import_events", lambda database: 0)
    assert run.main([mode]) == 0


def test_stop_without_a_tracker(capsys):
    assert run.main(["--stop"]) == 0
    assert "not running" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("result", "code", "text"),
    [(StopResult.STOPPED, 0, "stopped"), (StopResult.TIMED_OUT, 1, "did not stop")],
)
def test_stop_result(monkeypatch, capsys, result, code, text):
    monkeypatch.setattr(run, "request_stop", lambda: result)
    assert run.main(["--stop"]) == code
    captured = capsys.readouterr()
    assert text in captured.out + captured.err


def test_stop_works_with_a_broken_config(monkeypatch):
    monkeypatch.setattr(run, "load_config", lambda path: pytest.fail("config read"))
    assert run.main(["--stop"]) == 0


def status(capsys):
    assert run.main(["--status"]) == 0
    return capsys.readouterr().out


def test_status_before_the_first_start(config, capsys):
    out = status(capsys)
    assert "Tracker        not running" in out
    assert "nothing recorded" in out
    assert "Autostart      not installed" in out
    assert not config.data_dir.exists()


def test_status_shows_the_last_interval_without_its_process(config, capsys, monkeypatch):
    database = open_database(config.data_dir)
    with database.begin() as connection:
        for minute, name in ((0, "chrome.exe"), (5, "secret.exe")):
            start = T0 + timedelta(minutes=minute)
            repository.add_closed_interval(
                connection, Interval(name, "active", start, start + timedelta(minutes=5))
            )
    database.dispose()
    monkeypatch.setattr(run, "is_running", lambda: True)
    out = status(capsys)
    assert "Tracker        running" in out
    assert "2026-01-05 09:05:00 - 09:10:00" in out and "closed" in out
    assert ".exe" not in out


def test_status_of_a_supervisor_without_a_tracker(config, capsys):
    with StopSignal():
        assert "starting or waiting to restart" in status(capsys)


@pytest.mark.parametrize(
    ("task", "text"),
    [
        (AutostartTask(True, []), "installed"),
        (AutostartTask(False, []), "disabled"),
        (AutostartTask(True, [Path(r"C:\gone\pythonw.exe")]), r"missing: C:\gone\pythonw.exe"),
    ],
)
def test_status_of_the_task(config, capsys, monkeypatch, task, text):
    monkeypatch.setattr(autostart, "read_task", lambda: task)
    assert text in status(capsys)


def test_status_if_the_task_scheduler_cannot_be_read(config, capsys, monkeypatch):
    def fail():
        raise OSError("no access")

    monkeypatch.setattr(autostart, "read_task", fail)
    assert "unknown" in status(capsys)


def test_config_error_is_logged_without_a_console(config, monkeypatch, tmp_path, no_console):
    def fail(path):
        raise ConfigError("Missing required setting: tracker.x")

    monkeypatch.setattr(run, "load_config", fail)
    for mode in ([], ["--supervise"]):
        assert run.main(mode) != 0
    assert log_text(tmp_path / "default-logs").count("Missing required setting") == 2


@pytest.mark.parametrize("mode", [[], ["--supervise"]])
def test_failed_self_check_is_logged_and_nothing_starts(
    config, monkeypatch, tmp_path, no_console, mode
):
    monkeypatch.setattr(run, "find_problems", lambda project: ["No package x"])
    monkeypatch.setattr(run, "run_tracker", lambda *_, **__: pytest.fail("tracker started"))
    monkeypatch.setattr(run, "run_supervisor", lambda *_: pytest.fail("supervisor started"))
    assert run.main(mode) == 1
    assert "No package x" in log_text(tmp_path / "default-logs")


def test_unexpected_error_is_logged(config, monkeypatch, no_console):
    def fail(*_, **__):
        raise RuntimeError("boom")

    monkeypatch.setattr(run, "run_tracker", fail)
    assert run.main([]) == 1
    assert "boom" in log_text(config.log_dir)


@pytest.mark.parametrize(
    "mode", ["--summary", "--sessions", "--import-events", "--status", "--stop"]
)
def test_commands_without_a_console(config, monkeypatch, no_console, mode):
    monkeypatch.setattr(run, "import_events", lambda database: 0)
    assert run.main([mode]) == 0


def test_supervisor_starts_the_tracker_and_has_its_own_log(config, monkeypatch):
    calls = []
    monkeypatch.setattr(run, "run_supervisor", lambda command, stop: calls.append(command) or 0)
    assert run.main(["--supervise"]) == 0
    assert calls[0][1:] == [str(PROJECT / "run.py")]
    assert [file.name for file in config.log_dir.iterdir()] == ["supervisor.log"]


REAL_TRACKER = """
import sys
from pathlib import Path
import run
from app.tracker import engine, instance
from app.utils.config import Config
folder = Path(sys.argv[1])
instance.MUTEX_NAME, instance.STOP_EVENT_NAME = sys.argv[2:4]
run.load_config = lambda path: Config(1, 60, 60, "127.0.0.1", folder / "data", folder / "logs")
engine.import_events = lambda database: 0
sys.exit(run.main([]))
"""


def test_stop_ends_a_real_tracker_without_a_console(tmp_path, instance_names):
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    tracker = subprocess.Popen(
        [pythonw, "-c", REAL_TRACKER, tmp_path, *instance_names], cwd=PROJECT, env=os.environ
    )
    try:
        log, deadline = tmp_path / "logs" / "tracker.log", time.monotonic() + 20
        while time.monotonic() < deadline:
            if log.exists() and "Tracker started" in log.read_text(encoding="utf-8"):
                break
            time.sleep(0.1)
        time.sleep(1.5)
        assert instance.request_stop(timeout=10) is StopResult.STOPPED
        assert tracker.wait(5) == 0
    finally:
        tracker.kill()
    assert "Tracker stopped by --stop" in log.read_text(encoding="utf-8")
    database = open_database(tmp_path / "data")
    with database.connect() as connection:
        day = timedelta(days=1)
        now = datetime.now(timezone.utc)
        found = repository.read_intervals(connection, now - day, now + day)
    database.dispose()
    assert found and {interval.status for interval in found} == {"closed"}


@pytest.fixture
def messages(monkeypatch):
    """Windows that would be shown if there is no console."""
    shown = []
    monkeypatch.setattr(
        run.ctypes.windll.user32, "MessageBoxW", lambda *args: shown.append(args[1]), raising=False
    )
    return shown


@pytest.mark.parametrize("result", [run.server.Result.OPENED, run.server.Result.CLOSED])
def test_dashboard(config, monkeypatch, messages, result):
    monkeypatch.chdir(config.data_dir.parent)
    opened = []
    monkeypatch.setattr(run.server, "open_dashboard", lambda config: opened.append(config) or result)
    assert run.main(["--dashboard"]) == 0
    assert opened == [config]
    assert Path.cwd() == PROJECT
    assert messages == []


def test_dashboard_failure_is_shown_without_a_console(config, monkeypatch, messages):
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.chdir(PROJECT)
    monkeypatch.setattr(run.server, "open_dashboard", lambda config: run.server.Result.FAILED)
    assert run.main(["--dashboard"]) == 1
    assert str(run.server.PORT) in messages[0]
    assert "Port" in log_text(config.log_dir.parent / "default-logs")


def test_dashboard_failure_with_a_console_shows_no_window(config, monkeypatch, messages):
    monkeypatch.chdir(PROJECT)

    def fail(config):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(run.server, "open_dashboard", fail)
    assert run.main(["--dashboard"]) == 1
    assert messages == []


def test_dashboard_needs_a_valid_configuration(config, monkeypatch, messages):
    monkeypatch.setattr(sys, "stderr", None)

    def fail(path):
        raise ConfigError("wrong value")

    monkeypatch.setattr(run, "load_config", fail)
    monkeypatch.setattr(run.server, "open_dashboard", lambda config: pytest.fail("started"))
    assert run.main(["--dashboard"]) == 1
    assert "wrong value" in messages[0]
