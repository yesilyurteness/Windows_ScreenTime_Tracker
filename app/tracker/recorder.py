"""Writes the tracker's intervals to the database."""

from sqlalchemy import Connection, Engine

from app.database import repository
from app.tracker.intervals import Interval


class IntervalRecorder:
    """Keeps one open database row in step with the tracker's open interval."""

    def __init__(self, engine: Engine, checkpoint_interval_seconds: float) -> None:
        self._engine = engine
        self._checkpoint_interval = checkpoint_interval_seconds
        # The open row and the interval it was created for.
        self._row_id: int | None = None
        self._row: Interval | None = None
        self._last_write = 0.0
        # Closed intervals that are not committed yet. They survive a failed write.
        self._pending: list[Interval] = []

    def record(
        self, closed: list[Interval], open_interval: Interval | None, now_monotonic: float
    ) -> None:
        """Store the result of one sample. Writes only on a change or a due checkpoint.

        If this raises, nothing was written, and the next call writes the missing intervals.
        """
        self._pending += closed
        if self._pending or not _same_interval(self._row, open_interval):
            with self._engine.begin() as connection:
                self._finish_open_row(connection)
                row_id = (
                    repository.open_interval(connection, open_interval) if open_interval else None
                )
            self._row_id, self._row = row_id, open_interval
            self._pending = []
            self._last_write = now_monotonic
        elif open_interval and now_monotonic - self._last_write >= self._checkpoint_interval:
            with self._engine.begin() as connection:
                repository.checkpoint_interval(connection, self._row_id, open_interval)
            self._last_write = now_monotonic

    def _finish_open_row(self, connection: Connection) -> None:
        """Close the open row and insert the other pending intervals.

        The tracker does not return intervals without duration. The open row of such an
        interval is deleted, because the next interval has the same start.
        """
        found = False
        for interval in self._pending:
            if _same_interval(self._row, interval):
                repository.close_interval(connection, self._row_id, interval)
                found = True
        if self._row and not found:
            repository.delete_open_interval(connection, self._row_id)
        for interval in self._pending:
            if not _same_interval(self._row, interval):
                repository.add_closed_interval(connection, interval)


def _same_interval(first: Interval | None, second: Interval | None) -> bool:
    """Compare everything except the end and the status, which change over time."""
    if first is None or second is None:
        return first is second
    return (first.process_name, first.activity_type, first.start_time_utc) == (
        second.process_name,
        second.activity_type,
        second.start_time_utc,
    )
