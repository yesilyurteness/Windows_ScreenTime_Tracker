"""All reads and writes of usage intervals and system events.

The functions work on a connection and never commit. The caller decides what belongs in
one transaction.
"""

from datetime import datetime

from sqlalchemy import Connection, CursorResult, delete, func, insert, null, select, update
from sqlalchemy.dialects import sqlite

from app.database.models import system_events, usage_intervals
from app.tracker.intervals import CLOSED, ESTIMATED, OPEN, Interval
from app.tracker.system_monitor import StoredEvent

_columns = usage_intervals.c


class IntervalNotOpenError(Exception):
    """The row is no longer open, for example because a second tracker was started."""


def open_interval(connection: Connection, interval: Interval) -> int:
    """Insert an open row and return its id. Its end equals its start until a checkpoint."""
    return _insert(connection, interval, interval.start_time_utc, OPEN)


def checkpoint_interval(connection: Connection, row_id: int, interval: Interval) -> None:
    _update_open(connection, row_id, interval, OPEN)


def close_interval(connection: Connection, row_id: int, interval: Interval) -> None:
    """Write the final values. The end may be earlier than the last checkpoint."""
    _update_open(connection, row_id, interval, CLOSED)


def delete_open_interval(connection: Connection, row_id: int) -> None:
    """Remove an open row whose interval ended without any duration."""
    _require_one_row(connection.execute(delete(usage_intervals).where(*_is_open(row_id))))


def add_closed_interval(connection: Connection, interval: Interval) -> None:
    """Insert an interval that was never open, such as passive time."""
    _insert(connection, interval, interval.end_time_utc, CLOSED)


def reconcile_open_intervals(connection: Connection) -> int:
    """Mark rows left open by a crash as estimated and return their number.

    Their end stays at the last checkpoint, because the real end is unknown.
    """
    query = update(usage_intervals).where(_columns.status == OPEN).values(status=ESTIMATED)
    return connection.execute(query).rowcount


def add_system_event(
    connection: Connection,
    event_type: str,
    time_utc: datetime,
    source: str,
    description: str | None = None,
    raw_event_id: str | None = None,
) -> bool:
    """Insert a system event. Returns False if it is already stored, without an error."""
    result = connection.execute(
        sqlite.insert(system_events)
        .values(
            event_type=event_type,
            event_time_utc=time_utc,
            source=source,
            description=description,
            raw_event_id=raw_event_id,
        )
        .on_conflict_do_nothing(index_elements=["event_type", "event_time_utc", "source"])
    )
    return result.rowcount == 1


def latest_event_time(connection: Connection, source: str) -> datetime | None:
    query = select(func.max(system_events.c.event_time_utc)).where(system_events.c.source == source)
    return connection.execute(query).scalar_one()


def read_system_events(connection: Connection) -> list[StoredEvent]:
    """Return all events in time order. There are only a few dozen per day."""
    query = select(
        system_events.c.event_type,
        system_events.c.event_time_utc,
        system_events.c.source,
        system_events.c.description,
    ).order_by(system_events.c.event_time_utc)
    return [StoredEvent(*row) for row in connection.execute(query)]


def first_record_time(connection: Connection) -> datetime | None:
    return connection.execute(select(func.min(_columns.start_time_utc))).scalar_one()


def last_interval(connection: Connection) -> tuple[datetime, datetime, str] | None:
    """Start, end and status of the newest interval. The process name is not read."""
    query = (
        select(_columns.start_time_utc, _columns.end_time_utc, _columns.status)
        .order_by(_columns.start_time_utc.desc())
        .limit(1)
    )
    row = connection.execute(query).first()
    return tuple(row) if row else None


def read_intervals(
    connection: Connection, start_utc: datetime, end_utc: datetime
) -> list[Interval]:
    """Return the intervals that overlap the window, in time order and not clipped.

    A database of schema version 2, which the dashboard may still read, has no site column.
    Its intervals have no site.
    """
    site = _columns.site if has_site_column(connection) else null().label("site")
    query = (
        select(
            _columns.process_name,
            _columns.activity_type,
            _columns.start_time_utc,
            _columns.end_time_utc,
            _columns.status,
            site,
        )
        .where(_columns.end_time_utc > start_utc, _columns.start_time_utc < end_utc)
        .order_by(_columns.start_time_utc)
    )
    return [Interval(*row) for row in connection.execute(query)]


def has_site_column(connection: Connection) -> bool:
    columns = connection.exec_driver_sql("PRAGMA table_info(usage_intervals)")
    return any(row[1] == "site" for row in columns)


def _insert(connection: Connection, interval: Interval, end: datetime, status: str) -> int:
    result = connection.execute(
        insert(usage_intervals).values(
            process_name=interval.process_name,
            activity_type=interval.activity_type,
            start_time_utc=interval.start_time_utc,
            end_time_utc=end,
            duration_seconds=(end - interval.start_time_utc).total_seconds(),
            status=status,
            site=interval.site,
        )
    )
    return result.inserted_primary_key.id


def _update_open(connection: Connection, row_id: int, interval: Interval, status: str) -> None:
    result = connection.execute(
        update(usage_intervals)
        .where(*_is_open(row_id))
        .values(
            end_time_utc=interval.end_time_utc,
            duration_seconds=interval.duration_seconds,
            status=status,
        )
    )
    _require_one_row(result)


def _is_open(row_id: int) -> tuple:
    return _columns.id == row_id, _columns.status == OPEN


def _require_one_row(result: CursorResult) -> None:
    if result.rowcount != 1:
        raise IntervalNotOpenError("Interval is no longer open. Is another tracker running?")
