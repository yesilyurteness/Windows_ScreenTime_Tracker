import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError

from app.database import repository
from app.database.connection import (
    DATABASE_ERRORS,
    DB_FILE_NAME,
    open_database,
    open_readonly,
)
from app.database.migrations import SCHEMA_VERSION, SchemaError
from app.database.models import system_events, usage_intervals
from app.tracker.intervals import Interval
from app.tracker.system_monitor import StoredEvent
from app.utils.time_utils import utc_now

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
CHROME = "chrome.exe"


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def interval(start, end, process=CHROME, activity="active", status="closed"):
    return Interval(process, activity, at(start), at(end), status)


@pytest.fixture
def db(tmp_path):
    engine = open_database(tmp_path / "data")
    yield engine
    engine.dispose()


@pytest.fixture
def connection(db):
    with db.connect() as connection:
        yield connection


def rows(connection):
    return connection.execute(select(usage_intervals).order_by(usage_intervals.c.id)).all()


def test_open_database_creates_folder_and_schema(db, tmp_path):
    assert (tmp_path / "data" / DB_FILE_NAME).is_file()
    columns = {column["name"] for column in inspect(db).get_columns("usage_intervals")}
    assert columns == {
        "id",
        "process_name",
        "activity_type",
        "start_time_utc",
        "end_time_utc",
        "duration_seconds",
        "status",
        "created_at_utc",
        "site",
    }
    (index,) = inspect(db).get_indexes("usage_intervals")
    assert index["column_names"] == ["end_time_utc"]


@pytest.mark.parametrize(
    ("pragma", "value"),
    [
        ("journal_mode", "wal"),
        ("busy_timeout", 5000),
        ("foreign_keys", 1),
        ("user_version", SCHEMA_VERSION),
    ],
)
def test_pragmas(db, pragma, value):
    # Two connections at once, so that the second one is not the pooled first one.
    with db.connect() as first, db.connect() as second:
        for connection in (first, second):
            assert connection.execute(text(f"PRAGMA {pragma}")).scalar_one() == value


def test_open_checkpoint_close(connection):
    row_id = repository.open_interval(connection, interval(0, 7))
    (row,) = rows(connection)
    assert (row.status, row.end_time_utc, row.duration_seconds) == ("open", at(0), 0)
    assert row.created_at_utc.utcoffset() == timedelta(0)

    repository.checkpoint_interval(connection, row_id, interval(0, 60))
    (row,) = rows(connection)
    assert (row.status, row.end_time_utc, row.duration_seconds) == ("open", at(60), 60)

    # The end may move back: idle time begins at the last input, before the checkpoint.
    repository.close_interval(connection, row_id, interval(0, 42.5))
    (row,) = rows(connection)
    assert (row.status, row.end_time_utc, row.duration_seconds) == ("closed", at(42.5), 42.5)


@pytest.mark.parametrize(
    "change",
    [
        lambda c, i: repository.checkpoint_interval(c, i, interval(0, 20)),
        lambda c, i: repository.close_interval(c, i, interval(0, 20)),
        lambda c, i: repository.delete_open_interval(c, i),
    ],
)
def test_only_open_rows_can_be_changed(connection, change):
    row_id = repository.open_interval(connection, interval(0, 0))
    repository.close_interval(connection, row_id, interval(0, 10))
    with pytest.raises(repository.IntervalNotOpenError):
        change(connection, row_id)
    (row,) = rows(connection)
    assert (row.status, row.end_time_utc) == ("closed", at(10))


def test_delete_open_interval(connection):
    row_id = repository.open_interval(connection, interval(0, 0))
    repository.delete_open_interval(connection, row_id)
    assert rows(connection) == []


def test_reconcile_marks_only_open_rows(connection):
    repository.add_closed_interval(connection, interval(0, 10))
    row_id = repository.open_interval(connection, interval(10, 10))
    repository.checkpoint_interval(connection, row_id, interval(10, 70))
    closed_before = rows(connection)[0]

    assert repository.reconcile_open_intervals(connection) == 1
    closed, estimated = rows(connection)
    assert closed == closed_before
    assert (estimated.status, estimated.end_time_utc) == ("estimated", at(70))
    assert estimated.duration_seconds == 60
    assert repository.reconcile_open_intervals(connection) == 0


def test_same_start_cannot_be_written_twice(db):
    with db.begin() as connection:
        repository.add_closed_interval(connection, interval(0, 10))
    for write in (repository.add_closed_interval, repository.open_interval):
        with pytest.raises(IntegrityError), db.begin() as connection:
            write(connection, interval(0, 10))
    with db.connect() as connection:
        assert len(rows(connection)) == 1


@pytest.mark.parametrize(
    "bad",
    [
        interval(0, 1, process=None),
        interval(0, 1, activity="asleep"),
        interval(1, 0),
    ],
)
def test_invalid_rows_are_rejected(connection, bad):
    with pytest.raises(IntegrityError):
        repository.add_closed_interval(connection, bad)


def test_locked_rows_have_no_process(connection):
    item = interval(0, 10, process=None, activity="locked")
    repository.add_closed_interval(connection, item)
    assert repository.read_intervals(connection, at(0), at(10)) == [item]


def stored_events(connection):
    return [tuple(row) for row in connection.execute(select(system_events))]


def test_system_event_is_stored_once(connection):
    added = [repository.add_system_event(connection, "lock", at(5), "wts") for _ in range(2)]
    assert added == [True, False]
    assert stored_events(connection) == [(1, "lock", at(5), "wts", None, None)]


def test_system_events_that_differ_are_all_stored(connection):
    repository.add_system_event(connection, "shutdown", at(5), "endsession", "text")
    repository.add_system_event(connection, "shutdown", at(5), "console")
    repository.add_system_event(connection, "shutdown", at(6), "console")
    repository.add_system_event(connection, "logoff", at(6), "console")
    assert len(stored_events(connection)) == 4


def test_read_system_events_in_time_order(connection):
    repository.add_system_event(connection, "os_stop", at(9), "eventlog", "Provider 1: text", "4")
    repository.add_system_event(connection, "lock", at(5), "wts")
    assert repository.read_system_events(connection) == [
        StoredEvent("lock", at(5), "wts"),
        StoredEvent("os_stop", at(9), "eventlog", "Provider 1: text"),
    ]
    assert stored_events(connection)[0][-1] == "4"


def test_latest_event_time_of_a_source(connection):
    assert repository.latest_event_time(connection, "eventlog") is None
    for seconds, source in ((7, "eventlog"), (3, "eventlog"), (9, "wts")):
        repository.add_system_event(connection, "logon", at(seconds), source)
    assert repository.latest_event_time(connection, "eventlog") == at(7)


@pytest.mark.parametrize(
    ("description", "detail"),
    [("Kernel-Power 109: restart", "restart"), ("Kernel-General 13", None), (None, None)],
)
def test_event_detail(description, detail):
    assert StoredEvent("os_stop", at(0), "eventlog", description).detail == detail


def test_invalid_system_event_is_not_silently_dropped(connection):
    with pytest.raises(IntegrityError):
        repository.add_system_event(connection, None, at(5), "wts")


def test_error_text_does_not_contain_process_names(connection):
    repository.add_closed_interval(connection, interval(0, 10))
    with pytest.raises(IntegrityError) as error:
        repository.add_closed_interval(connection, interval(0, 10))
    assert CHROME not in str(error.value)


def test_read_intervals_returns_overlapping_rows_in_order(connection):
    items = [
        interval(0, 10),
        interval(10, 20),
        interval(20, 30, process=None, activity="passive"),
        interval(30, 40),
        interval(40, 50),
    ]
    for item in reversed(items):
        repository.add_closed_interval(connection, item)
    # Rows that only touch the window at its edge are outside.
    assert repository.read_intervals(connection, at(10), at(40)) == items[1:4]
    assert repository.read_intervals(connection, at(15), at(16)) == [items[1]]


def test_read_intervals_keeps_status(connection):
    repository.open_interval(connection, interval(5, 5))
    (item,) = repository.read_intervals(connection, at(0), at(10))
    assert item == interval(5, 5, status="open")


def test_other_time_zones_are_stored_as_utc_and_round_trip(connection):
    istanbul = timezone(timedelta(hours=3))
    start = datetime(2026, 1, 5, 1, 30, tzinfo=istanbul)
    end = start + timedelta(minutes=5)
    repository.add_closed_interval(connection, Interval(CHROME, "active", start, end))

    stored = connection.execute(
        text("SELECT start_time_utc, end_time_utc FROM usage_intervals")
    ).one()
    assert stored == ("2026-01-04T22:30:00.000000+00:00", "2026-01-04T22:35:00.000000+00:00")
    (row,) = rows(connection)
    assert (row.start_time_utc, row.end_time_utc) == (start, end)
    assert row.start_time_utc.utcoffset() == timedelta(0)


def test_mixed_time_zones_sort_chronologically(connection):
    east, west = timezone(timedelta(hours=3)), timezone(timedelta(hours=-5))
    for start in (at(3).astimezone(west), at(1), at(2).astimezone(east), at(0.5)):
        repository.add_closed_interval(
            connection, Interval(CHROME, "active", start, start + timedelta(seconds=0.1))
        )
    found = repository.read_intervals(connection, at(0), at(10))
    assert [item.start_time_utc for item in found] == [at(0.5), at(1), at(2), at(3)]


def test_naive_datetime_is_rejected(connection):
    naive = datetime(2026, 1, 5, 9, 0)
    with pytest.raises(StatementError, match="time zone"):
        repository.add_closed_interval(
            connection, Interval(CHROME, "active", naive, naive + timedelta(seconds=1))
        )


def test_last_interval_has_times_and_status_but_no_process(db):
    with db.begin() as connection:
        assert repository.last_interval(connection) is None
        repository.add_closed_interval(connection, interval(0, 10))
        repository.open_interval(connection, interval(10, 20))
        assert repository.last_interval(connection) == (at(10), at(10), "open")


def test_first_record_time(db):
    with db.begin() as connection:
        assert repository.first_record_time(connection) is None
        repository.add_closed_interval(connection, interval(10, 20))
        repository.add_closed_interval(connection, interval(0, 10))
        assert repository.first_record_time(connection) == at(0)


def test_readonly_connection_reads_but_never_writes(tmp_path):
    open_database(tmp_path).dispose()
    engine = open_readonly(tmp_path)
    with engine.connect() as connection:
        assert repository.read_system_events(connection) == []
        with pytest.raises(OperationalError):
            connection.exec_driver_sql("DELETE FROM system_events")
    engine.dispose()


def test_readonly_creates_nothing(tmp_path):
    with pytest.raises(DATABASE_ERRORS):
        open_readonly(tmp_path / "missing")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("version", [1, 99])
def test_readonly_refuses_and_keeps_another_schema_version(tmp_path, version):
    engine = open_database(tmp_path)
    with engine.begin() as connection:
        connection.exec_driver_sql(f"PRAGMA user_version = {version}")
    engine.dispose()
    with pytest.raises(SchemaError):
        open_readonly(tmp_path)
    with sqlite3.connect(tmp_path / DB_FILE_NAME) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (version,)
    connection.close()


def test_readonly_works_while_the_tracker_writes(tmp_path):
    writer = open_database(tmp_path)
    reader = open_readonly(tmp_path)
    with writer.begin() as writing:
        repository.add_system_event(writing, "lock", utc_now(), "wts")
        with reader.connect() as connection:
            assert repository.read_system_events(connection) == []
    with reader.connect() as connection:
        assert len(repository.read_system_events(connection)) == 1
    reader.dispose()
    writer.dispose()
