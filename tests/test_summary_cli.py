from datetime import date, datetime, time, timedelta

import pytest

import run
from app.database import repository
from app.database.connection import DB_FILE_NAME, open_database
from app.tracker.intervals import Interval
from app.utils.config import Config

DAY = date(2026, 1, 5)


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")
    monkeypatch.setattr(run, "load_config", lambda path: config)
    monkeypatch.setattr(run, "run_tracker", lambda config: pytest.fail("tracker started"))
    return config


@pytest.fixture
def db(config):
    db = open_database(config.data_dir)
    yield db
    db.dispose()


def interval(start, minutes, process="chrome.exe"):
    begin = datetime.combine(DAY, start).astimezone()
    return Interval(process, "active", begin, begin + timedelta(minutes=minutes))


def add(db, item):
    with db.begin() as connection:
        repository.add_closed_interval(connection, item)


def test_summary_reads_the_database_without_a_tracker(db, capsys):
    add(db, interval(time(9), 83))
    db.dispose()
    assert run.main(["--summary", "--date", "2026-01-05"]) == 0
    assert "chrome.exe  1 h 23 min" in capsys.readouterr().out


def test_summary_splits_at_local_midnight(db, capsys):
    add(db, interval(time(23, 50), 25))
    run.main(["--summary", "--date", "2026-01-05"])
    assert "Active   10 min" in capsys.readouterr().out
    run.main(["--summary", "--date", "2026-01-06"])
    assert "Active   15 min" in capsys.readouterr().out


def test_summary_defaults_to_today(config, capsys):
    assert run.main(["--summary"]) == 0
    assert f"Summary for {date.today()}" in capsys.readouterr().out


def test_summary_works_during_an_unfinished_write(db, capsys):
    add(db, interval(time(9), 5))
    with db.connect() as writer:
        repository.add_closed_interval(writer, interval(time(10), 5, "Code.exe"))
        assert run.main(["--summary", "--date", "2026-01-05"]) == 0
    out = capsys.readouterr().out
    assert "chrome.exe" in out and "Code.exe" not in out


def test_summary_leaves_open_rows_open(db, capsys):
    with db.begin() as connection:
        repository.open_interval(connection, interval(time(9), 0))
    run.main(["--summary", "--date", "2026-01-05"])
    assert "1 interval(s) still open" in capsys.readouterr().out
    with db.begin() as connection:
        assert repository.reconcile_open_intervals(connection) == 1


def test_summary_without_a_database_creates_nothing(config, capsys):
    assert run.main(["--summary", "--date", "2026-01-05"]) == 0
    assert "No active time recorded." in capsys.readouterr().out
    assert not config.data_dir.exists()
    assert not config.log_dir.exists()


def test_unreadable_database_is_reported(config, capsys):
    config.data_dir.mkdir()
    (config.data_dir / DB_FILE_NAME).write_bytes(b"not a database" * 100)
    assert run.main(["--summary"]) == 1
    assert "Cannot read the database" in capsys.readouterr().err


@pytest.mark.parametrize(
    "arguments",
    [
        ["--date", "2026-01-05"],
        ["--summary", "--date", "05.01.2026"],
        ["--summary", "--date", "2026-02-30"],
        ["--summary", "--date", "9999-12-31"],
        ["--summary", "--probe"],
    ],
)
def test_invalid_arguments(config, arguments):
    with pytest.raises(SystemExit) as error:
        run.main(arguments)
    assert error.value.code == 2
