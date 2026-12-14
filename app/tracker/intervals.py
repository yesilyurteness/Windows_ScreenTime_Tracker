"""Turns periodic samples into active/idle intervals. No Windows or database code."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple

ACTIVE = "active"
IDLE = "idle"
UNKNOWN_PROCESS = "unknown"

GAP_POLL_MULTIPLIER = 3
MIN_GAP_SECONDS = 5


@dataclass(frozen=True)
class Interval:
    """A closed interval. The end is always after the start."""

    process_name: str
    activity_type: str
    start_time_utc: datetime
    end_time_utc: datetime

    @property
    def duration_seconds(self) -> float:
        return (self.end_time_utc - self.start_time_utc).total_seconds()


class _OpenInterval(NamedTuple):
    process_name: str
    activity_type: str
    start: datetime


class IntervalTracker:
    """Keeps one open interval in memory and returns intervals as they close.

    Gaps: if two samples are more than max(3 x poll interval, 5 s) apart on the monotonic
    clock, the computer was most likely asleep or the process suspended. What happened in
    between is unknown, so the open interval ends at the last sample and the gap is not
    counted. Three polls tolerate a late sample, and the 5 s floor keeps short system
    stalls from splitting intervals when the poll interval is small. The limit is a
    constant because it separates measured from unmeasured time; it is not a preference.

    The wall clock is never followed backwards. If it is set back, time is held at the
    latest value seen until the clock catches up, so intervals cannot overlap.
    """

    def __init__(self, poll_interval_seconds: float, idle_threshold_seconds: float) -> None:
        self._idle_threshold = idle_threshold_seconds
        self._gap_limit = max(GAP_POLL_MULTIPLIER * poll_interval_seconds, MIN_GAP_SECONDS)
        self._open: _OpenInterval | None = None
        # Time of the last sample. Only meaningful while an interval is open.
        self._last_utc: datetime | None = None
        self._last_monotonic = 0.0

    def observe(
        self,
        now_utc: datetime,
        now_monotonic: float,
        process_name: str | None,
        idle_seconds: float,
    ) -> list[Interval]:
        """Process one sample and return the intervals it closed.

        Usually zero or one. Two when the idle threshold is reached in the same sample as
        an application change: the idle time before the change belongs to the old process.
        """
        process = UNKNOWN_PROCESS if process_name is None else process_name
        activity = IDLE if idle_seconds >= self._idle_threshold else ACTIVE
        now = self._not_before_last(now_utc)
        closed: list[Interval | None] = []

        if self._open and self._is_gap(now_monotonic):
            closed.append(self._close_at(self._last_utc))

        if self._open and self._open.activity_type == ACTIVE and activity == IDLE:
            old = self._open
            # Idle begins at the last input, not when the threshold is reached.
            idle_start = max(now - timedelta(seconds=idle_seconds), old.start)
            closed.append(self._close_at(idle_start))
            self._open = _OpenInterval(old.process_name, IDLE, idle_start)

        if self._open and self._open[:2] != (process, activity):
            closed.append(self._close_at(now))

        if self._open is None:
            self._open = _OpenInterval(process, activity, now)

        self._last_utc = now
        self._last_monotonic = now_monotonic
        return [interval for interval in closed if interval]

    def close(self, now_utc: datetime, now_monotonic: float) -> Interval | None:
        """End the open interval at shutdown. The gap rule applies here as well."""
        if self._open is None:
            return None
        if self._is_gap(now_monotonic):
            return self._close_at(self._last_utc)
        return self._close_at(self._not_before_last(now_utc))

    def _is_gap(self, now_monotonic: float) -> bool:
        return now_monotonic - self._last_monotonic > self._gap_limit

    def _not_before_last(self, now_utc: datetime) -> datetime:
        return now_utc if self._last_utc is None else max(now_utc, self._last_utc)

    def _close_at(self, end: datetime) -> Interval | None:
        """Clear the open interval. Returns None if it has no duration."""
        process_name, activity_type, start = self._open
        self._open = None
        return Interval(process_name, activity_type, start, end) if end > start else None
