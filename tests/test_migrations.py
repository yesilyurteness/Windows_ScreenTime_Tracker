import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, text

from app.database import migrations, repository
from app.database.connection import (
    DB_FILE_NAME,
    open_database,
    open_readonly,
    readonly_schema_version,
)
from app.database.migrations import SCHEMA_VERSION, SchemaError
from app.tracker.intervals import Interval

# The schema exactly as version 0.1.1 created it.
V1_SCHEMA = """
CREATE TABLE usage_intervals (
	id INTEGER NOT NULL,
	process_name VARCHAR,
	activity_type VARCHAR NOT NULL,
	start_time_utc VARCHAR NOT NULL,
	end_time_utc VARCHAR NOT NULL,
	duration_seconds FLOAT NOT NULL,
	status VARCHAR NOT NULL,
	created_at_utc VARCHAR NOT NULL,
	PRIMARY KEY (id),
	CHECK (activity_type IN ('active', 'idle', 'passive')),
	CHECK (status IN ('open', 'closed', 'estimated')),
	CHECK (process_name IS NOT NULL OR activity_type = 'passive'),
	CHECK (end_time_utc >= start_time_utc),
	UNIQUE (start_time_utc)
);
CREATE INDEX ix_usage_intervals_end_time_utc ON usage_intervals (end_time_utc);
PRAGMA user_version = 1;
"""


def stamp(second):
    return f"2026-01-05T09:00:{second:02}.000000+00:00"


# The ids have a hole, because zero-length rows are deleted.
V1_ROWS = [
    (1, "chrome.exe", "active", stamp(0), stamp(10), 10.0, "closed", stamp(0)),
    (2, "chrome.exe", "idle", stamp(10), stamp(20), 10.0, "estimated", stamp(10)),
    (5, None, "passive", stamp(20), stamp(30), 10.0, "closed", stamp(30)),
    (6, "Code.exe", "active", stamp(30), stamp(30), 0.0, "open", stamp(30)),
]


def connect(path):
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def read(path, query):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


@pytest.fixture
def v1(tmp_path):
    path = tmp_path / DB_FILE_NAME
    connection = connect(path)
    connection.executescript(V1_SCHEMA)
    connection.executemany("INSERT INTO usage_intervals VALUES (?, ?, ?, ?, ?, ?, ?, ?)", V1_ROWS)
    connection.commit()
    connection.close()
    return path


def backups(path):
    return sorted(path.parent.glob(f"{DB_FILE_NAME}.v*.bak"))


def without_site(rows):
    """Rows of an older version, read after the migration: the site is empty."""
    return [(*row, None) for row in rows]


def test_v1_rows_are_kept(v1):
    open_database(v1.parent).dispose()
    assert read(v1, "SELECT * FROM usage_intervals ORDER BY id") == without_site(V1_ROWS)
    assert read(v1, "PRAGMA user_version") == [(SCHEMA_VERSION,)]


def test_migrated_schema_equals_a_new_one(v1, tmp_path):
    open_database(v1.parent).dispose()
    open_database(tmp_path / "new").dispose()
    query = "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
    assert read(v1, query) == read(tmp_path / "new" / DB_FILE_NAME, query)


def test_locked_intervals_and_events_can_be_written_after_migration(v1):
    db = open_database(v1.parent)
    start = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)
    with db.begin() as connection:
        repository.add_closed_interval(
            connection, Interval(None, "locked", start, start + timedelta(seconds=5))
        )
        repository.add_system_event(connection, "lock", start, "wts")
    assert "ix_usage_intervals_end_time_utc" in {
        index["name"] for index in inspect(db).get_indexes("usage_intervals")
    }
    db.dispose()


def test_backup_is_a_complete_v1_database(v1):
    # This row is committed but still in the WAL file, which a plain file copy would miss.
    writer = connect(v1)
    row = (7, "late.exe", "active", stamp(40), stamp(50), 10.0, "closed", stamp(40))
    writer.execute("INSERT INTO usage_intervals VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
    writer.commit()
    open_database(v1.parent).dispose()
    writer.close()

    (backup,) = backups(v1)
    assert read(backup, "SELECT * FROM usage_intervals ORDER BY id") == [*V1_ROWS, row]
    assert read(backup, "PRAGMA user_version") == [(1,)]
    assert read(backup, "PRAGMA integrity_check") == [("ok",)]


def test_migration_runs_once(v1):
    open_database(v1.parent).dispose()
    open_database(v1.parent).dispose()
    assert len(backups(v1)) == 1


def test_new_database_needs_no_backup(tmp_path):
    open_database(tmp_path).dispose()
    assert backups(tmp_path / DB_FILE_NAME) == []


def test_failed_migration_changes_nothing_and_can_be_repeated(v1, monkeypatch):
    def fail(*args):
        raise SchemaError("row count differs")

    before = read(v1, "SELECT sql FROM sqlite_master ORDER BY name")
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "_check_row_count", fail)
        with pytest.raises(SchemaError):
            open_database(v1.parent)
    assert read(v1, "SELECT sql FROM sqlite_master ORDER BY name") == before
    assert read(v1, "SELECT * FROM usage_intervals ORDER BY id") == V1_ROWS
    assert read(v1, "PRAGMA user_version") == [(1,)]

    open_database(v1.parent).dispose()
    assert read(v1, "SELECT * FROM usage_intervals ORDER BY id") == without_site(V1_ROWS)


def test_row_count_difference_is_an_error():
    migrations._check_row_count(3, 3)
    with pytest.raises(SchemaError, match="3 .* 2"):
        migrations._check_row_count(3, 2)


def test_without_a_backup_nothing_is_migrated(v1, monkeypatch):
    def fail(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(migrations, "_back_up", fail)
    with pytest.raises(OSError):
        open_database(v1.parent)
    assert read(v1, "PRAGMA user_version") == [(1,)]


def test_newer_schema_is_rejected(tmp_path):
    db = open_database(tmp_path)
    with db.begin() as connection:
        connection.execute(text(f"PRAGMA user_version = {SCHEMA_VERSION + 1}"))
    db.dispose()
    with pytest.raises(SchemaError, match="newer"):
        open_database(tmp_path)


# The schema exactly as version 1.0 created it.
V2_SCHEMA = """
CREATE TABLE system_events (
	id INTEGER NOT NULL,
	event_type VARCHAR NOT NULL,
	event_time_utc VARCHAR NOT NULL,
	source VARCHAR NOT NULL,
	description VARCHAR,
	raw_event_id VARCHAR,
	PRIMARY KEY (id),
	UNIQUE (event_type, event_time_utc, source)
);
CREATE TABLE usage_intervals (
	id INTEGER NOT NULL,
	process_name VARCHAR,
	activity_type VARCHAR NOT NULL,
	start_time_utc VARCHAR NOT NULL,
	end_time_utc VARCHAR NOT NULL,
	duration_seconds FLOAT NOT NULL,
	status VARCHAR NOT NULL,
	created_at_utc VARCHAR NOT NULL,
	PRIMARY KEY (id),
	CHECK (activity_type IN ('active', 'idle', 'passive', 'locked')),
	CHECK (status IN ('open', 'closed', 'estimated')),
	CHECK (process_name IS NOT NULL OR activity_type IN ('passive', 'locked')),
	CHECK (end_time_utc >= start_time_utc),
	UNIQUE (start_time_utc)
);
CREATE INDEX ix_usage_intervals_end_time_utc ON usage_intervals (end_time_utc);
PRAGMA user_version = 2;
"""
V2_ROWS = [
    (1, "chrome.exe", "active", stamp(0), stamp(10), 10.0, "closed", stamp(0)),
    (2, None, "locked", stamp(10), stamp(20), 10.0, "closed", stamp(10)),
]
V2_EVENT = (1, "os_start", stamp(0), "eventlog", "Kernel-Boot 27: full boot", "42")


@pytest.fixture
def v2(tmp_path):
    path = tmp_path / DB_FILE_NAME
    connection = connect(path)
    connection.executescript(V2_SCHEMA)
    connection.executemany("INSERT INTO usage_intervals VALUES (?, ?, ?, ?, ?, ?, ?, ?)", V2_ROWS)
    connection.execute("INSERT INTO system_events VALUES (?, ?, ?, ?, ?, ?)", V2_EVENT)
    connection.commit()
    connection.close()
    return path


def test_v2_gets_an_empty_site_column(v2):
    open_database(v2.parent).dispose()
    assert read(v2, "SELECT * FROM usage_intervals ORDER BY id") == without_site(V2_ROWS)
    assert read(v2, "SELECT * FROM system_events") == [V2_EVENT]
    assert read(v2, "PRAGMA user_version") == [(SCHEMA_VERSION,)]


def test_v2_backup_is_kept_next_to_the_database(v2):
    open_database(v2.parent).dispose()
    backup = v2.with_name("screen_time.v2-backup.db")
    assert read(backup, "SELECT * FROM usage_intervals ORDER BY id") == V2_ROWS
    assert read(backup, "PRAGMA user_version") == [(2,)]
    assert read(backup, "PRAGMA integrity_check") == [("ok",)]


def test_existing_v2_backup_is_not_replaced(v2):
    old = v2.with_name("screen_time.v2-backup.db")
    old.write_bytes(b"older backup")
    open_database(v2.parent).dispose()
    assert old.read_bytes() == b"older backup"
    (new,) = v2.parent.glob("screen_time.v2-backup-*.db")
    assert read(new, "SELECT count(*) FROM usage_intervals") == [(2,)]


def test_v2_without_backup_is_not_migrated(v2, monkeypatch):
    def fail(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(migrations, "_back_up", fail)
    with pytest.raises(OSError):
        open_database(v2.parent)
    assert read(v2, "PRAGMA user_version") == [(2,)]


def test_migrated_v2_stores_sites(v2):
    db = open_database(v2.parent)
    start = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)
    with db.begin() as connection:
        repository.add_closed_interval(
            connection,
            Interval("chrome.exe", "active", start, start + timedelta(seconds=5), site="YouTube"),
        )
        found = repository.read_intervals(connection, start, start + timedelta(hours=1))
    db.dispose()
    assert [interval.site for interval in found] == ["YouTube"]


def test_v2_can_be_read_without_migration(v2):
    db = open_readonly(v2.parent)
    with db.connect() as connection:
        found = repository.read_intervals(
            connection,
            datetime(2026, 1, 5, tzinfo=timezone.utc),
            datetime(2026, 1, 6, tzinfo=timezone.utc),
        )
    db.dispose()
    assert [(i.process_name, i.site) for i in found] == [("chrome.exe", None), (None, None)]
    assert read(v2, "PRAGMA user_version") == [(2,)]
    assert readonly_schema_version(v2.parent) == 2


@pytest.mark.parametrize("version", [1, SCHEMA_VERSION + 1])
def test_readonly_refuses_other_versions(v2, version):
    connection = sqlite3.connect(v2)
    connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()
    with pytest.raises(SchemaError):
        open_readonly(v2.parent)
