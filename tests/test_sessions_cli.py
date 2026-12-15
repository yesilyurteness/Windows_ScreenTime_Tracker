from datetime import date, datetime, timedelta, timezone

import pytest

import run
from app.database import repository
from app.database.connection import DB_FILE_NAME, open_database
from app.tracker import event_log
from app.tracker.event_log import LogEntry
from app.utils.config import Config

START = datetime(2026, 1, 5, 9, 0).astimezone(timezone.utc)
ENTRIES = [
    LogEntry("os_start", START, "Kernel-Boot 27: full boot", "1"),
    LogEntry("logon", START + timedelta(minutes=1), "Winlogon 7001", "2"),
    LogEntry("logoff", START + timedelta(hours=1), "Winlogon 7002", "3"),
    LogEntry("os_stop", START + timedelta(hours=1, seconds=9), "Kernel-General 13", "4"),
]


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")
    monkeypatch.setattr(run, "load_config", lambda path: config)
    monkeypatch.setattr(run, "run_tracker", lambda config: pytest.fail("tracker started"))
    monkeypatch.setattr(event_log, "read_events", lambda since: ENTRIES)
    return config


@pytest.fixture
def db(config):
    db = open_database(config.data_dir)
    yield db
    db.dispose()


def fail(since):
    raise OSError(r"C:\Users\someone")


def test_import_reports_the_number_of_new_events(config, capsys):
    assert run.main(["--import-events"]) == 0
    assert "4 new event(s)" in capsys.readouterr().out
    assert run.main(["--import-events"]) == 0
    assert "0 new event(s)" in capsys.readouterr().out


def test_failed_import_returns_nonzero(config, monkeypatch, capsys):
    monkeypatch.setattr(event_log, "read_events", fail)
    assert run.main(["--import-events"]) == 1
    err = capsys.readouterr().err
    assert "Cannot import" in err and "someone" not in err


def test_sessions_imports_first(db, capsys):
    assert run.main(["--sessions", "--date", "2026-01-05"]) == 0
    out = capsys.readouterr().out
    assert "Sessions for 2026-01-05" in out
    assert "09:00 - 10:00" in out


def test_sessions_uses_stored_events_if_the_log_cannot_be_read(config, monkeypatch, capsys):
    run.main(["--import-events"])
    monkeypatch.setattr(event_log, "read_events", fail)
    assert run.main(["--sessions", "--date", "2026-01-05"]) == 0
    captured = capsys.readouterr()
    assert "09:00 - 10:00" in captured.out
    assert "may be incomplete" in captured.err and "someone" not in captured.err


def test_days_include_today_and_are_in_order(db, capsys):
    assert run.main(["--sessions", "--days", "3"]) == 0
    out = capsys.readouterr().out
    days = [line.split()[-1] for line in out.splitlines() if line.startswith("Sessions for")]
    assert days == [str(date.today() - timedelta(days=n)) for n in (2, 1, 0)]


def test_sessions_defaults_to_today(db, capsys):
    run.main(["--sessions"])
    out = capsys.readouterr().out
    assert out.count("Sessions for") == 1 and str(date.today()) in out


def test_sessions_without_a_database_creates_nothing(config, capsys):
    assert run.main(["--sessions"]) == 0
    assert "--import-events" in capsys.readouterr().out
    assert not config.data_dir.exists()


@pytest.mark.parametrize("mode", ["--sessions", "--import-events"])
def test_unreadable_database_is_reported(config, capsys, mode):
    config.data_dir.mkdir()
    (config.data_dir / DB_FILE_NAME).write_bytes(b"not a database" * 100)
    assert run.main([mode]) == 1
    assert "database" in capsys.readouterr().err


def test_summary_does_not_import(db, capsys):
    assert run.main(["--summary"]) == 0
    with db.connect() as connection:
        assert repository.read_system_events(connection) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ["--days", "2"],
        ["--summary", "--days", "2"],
        ["--import-events", "--date", "2026-01-05"],
        ["--sessions", "--days", "0"],
        ["--sessions", "--days", "x"],
        ["--sessions", "--days", "367"],
        ["--sessions", "--date", "2026-02-30"],
        ["--sessions", "--days", "2", "--date", "2026-01-05"],
        ["--sessions", "--summary"],
        ["--sessions", "--import-events"],
    ],
)
def test_invalid_arguments(config, arguments):
    with pytest.raises(SystemExit) as error:
        run.main(arguments)
    assert error.value.code == 2
