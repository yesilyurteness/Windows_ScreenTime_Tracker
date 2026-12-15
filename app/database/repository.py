"""All reads and writes of usage intervals and system events.

The functions work on a connection and never commit. The caller decides what belongs in
one transaction.
"""

from datetime import datetime

from sqlalchemy import Connection, CursorResult, delete, insert, select, update
from sqlalchemy.dialects import sqlite

from app.database.models import system_events, usage_intervals
from app.tracker.intervals import CLOSED, ESTIMATED, OPEN, Interval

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
) -> None:
    """Insert a system event. One that is already stored is ignored."""
    connection.execute(
        sqlite.insert(system_events)
        .values(
            event_type=event_type,
            event_time_utc=time_utc,
            source=source,
            description=description,
        )
        .on_conflict_do_nothing(index_elements=["event_type", "event_time_utc", "source"])
    )


def read_intervals(
    connection: Connection, start_utc: datetime, end_utc: datetime
) -> list[Interval]:
    """Return the intervals that overlap the window, in time order and not clipped."""
    query = (
        select(
            _columns.process_name,
            _columns.activity_type,
            _columns.start_time_utc,
            _columns.end_time_utc,
            _columns.status,
        )
        .where(_columns.end_time_utc > start_utc, _columns.start_time_utc < end_utc)
        .order_by(_columns.start_time_utc)
    )
    return [Interval(*row) for row in connection.execute(query)]


def _insert(connection: Connection, interval: Interval, end: datetime, status: str) -> int:
    result = connection.execute(
        insert(usage_intervals).values(
            process_name=interval.process_name,
            activity_type=interval.activity_type,
            start_time_utc=interval.start_time_utc,
            end_time_utc=end,
            duration_seconds=(end - interval.start_time_utc).total_seconds(),
            status=status,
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
