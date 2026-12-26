"""Turns periodic samples and system events into intervals. No Windows or database code."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple

ACTIVE = "active"
IDLE = "idle"
PASSIVE = "passive"
LOCKED = "locked"
UNKNOWN_PROCESS = "unknown"

OPEN = "open"
CLOSED = "closed"
ESTIMATED = "estimated"  # The tracker stopped unexpectedly, so the real end is unknown.

GAP_POLL_MULTIPLIER = 3
MIN_GAP_SECONDS = 5


@dataclass(frozen=True)
class Interval:
    """A period with one process and one activity type.

    Closed intervals end after they start. Open and estimated ones end at the last known
    time, which can equal the start. process_name is None only for passive and locked
    intervals. Their time is neither active nor idle.

    site is the name of a known website in a browser, from config/sites.yaml. It is None for
    every other window, and the window title itself is never kept.
    """

    process_name: str | None
    activity_type: str
    start_time_utc: datetime
    end_time_utc: datetime
    status: str = CLOSED
    site: str | None = None

    @property
    def duration_seconds(self) -> float:
        return (self.end_time_utc - self.start_time_utc).total_seconds()


class _OpenInterval(NamedTuple):
    process_name: str | None
    activity_type: str
    start: datetime
    site: str | None = None


class IntervalTracker:
    """Keeps one open interval in memory and returns intervals as they close.

    Gaps: if two samples are more than max(3 x poll interval, 5 s) apart on the monotonic
    clock, the computer was most likely asleep or the process suspended. What happened in
    between is unknown, so the open interval ends at the last sample and the gap itself
    becomes a passive interval without a process. Three polls tolerate a late sample, and
    the 5 s floor keeps short system stalls from splitting intervals when the poll interval
    is small. The limit is a constant because it separates measured from unmeasured time;
    it is not a preference.

    The wall clock is never followed backwards. If it is set back, time is held at the
    latest value seen until the clock catches up, so intervals cannot overlap.

    Lock: samples do not count until the unlock event. The gap rule still applies.

    Sleep: from the suspend event on, time is passive and samples are ignored, because the
    computer keeps running for a moment. Sleep ends at the resume event or at the first
    sample later than the gap limit, whichever comes first. After waking, samples can
    arrive before the resume event, and the event can be missing altogether. Windows does
    not repeat the lock event after waking, so the locked state is kept during sleep.
    """

    def __init__(self, poll_interval_seconds: float, idle_threshold_seconds: float) -> None:
        self._idle_threshold = idle_threshold_seconds
        self._gap_limit = max(GAP_POLL_MULTIPLIER * poll_interval_seconds, MIN_GAP_SECONDS)
        self._open: _OpenInterval | None = None
        self._locked = False
        self._suspended = False
        # Time of the last sample or event. During sleep it stays at the suspend event.
        self._last_utc: datetime | None = None
        self._last_monotonic = 0.0

    @property
    def is_locked(self) -> bool:
        return self._locked

    @property
    def open_interval(self) -> Interval | None:
        """The interval in progress, measured up to the last sample or event."""
        if self._open is None:
            return None
        return _interval(self._open, self._last_utc, OPEN)

    def observe(
        self,
        now_utc: datetime,
        now_monotonic: float,
        process_name: str | None,
        idle_seconds: float,
        site: str | None = None,
    ) -> list[Interval]:
        """Process one sample and return the intervals it closed.

        A change of site in the same browser starts a new interval, like a change of process.

        Usually zero or one. Two after a gap (the old interval and the passive one), or when
        the idle threshold is reached in the same sample as an application change: the idle
        time before the change belongs to the old process. Process and idle time are
        ignored while locked.
        """
        is_gap = self._is_gap(now_monotonic)
        if self._suspended and not is_gap:
            return []
        self._suspended = False
        process = UNKNOWN_PROCESS if process_name is None else process_name
        activity = IDLE if idle_seconds >= self._idle_threshold else ACTIVE
        now = self._not_before_last(now_utc)
        closed = self._close_gap(now) if is_gap else []

        if self._locked:
            if self._open is None:
                self._open = _OpenInterval(None, LOCKED, now)
            self._set_last(now, now_monotonic)
            return _without_empty(closed)

        if self._open and self._open.activity_type == ACTIVE and activity == IDLE:
            old = self._open
            # Idle begins at the last input, not when the threshold is reached.
            idle_start = max(now - timedelta(seconds=idle_seconds), old.start)
            closed.append(self._close_at(idle_start))
            self._open = _OpenInterval(old.process_name, IDLE, idle_start, old.site)

        if self._open and (self._open.process_name, self._open.activity_type, self._open.site) != (
            process,
            activity,
            site,
        ):
            closed.append(self._close_at(now))

        if self._open is None:
            # After an unlock or resume event, tracking continues from that event.
            start = now if closed or self._last_utc is None else self._last_utc
            self._open = _OpenInterval(process, activity, start, site)

        self._set_last(now, now_monotonic)
        return _without_empty(closed)

    def lock(self, now_utc: datetime, now_monotonic: float) -> list[Interval]:
        if self._locked:
            return []
        self._locked = True
        if self._suspended:
            return []
        return self._switch(now_utc, now_monotonic, LOCKED)

    def unlock(self, now_utc: datetime, now_monotonic: float) -> list[Interval]:
        """The next sample decides what follows. Its interval starts at the unlock."""
        if not self._locked:
            return []
        self._locked = False
        self._suspended = False
        return self._switch(now_utc, now_monotonic, None)

    def suspend(self, now_utc: datetime, now_monotonic: float) -> list[Interval]:
        if self._suspended:
            return []
        self._suspended = True
        return self._switch(now_utc, now_monotonic, PASSIVE)

    def resume(self, now_utc: datetime, now_monotonic: float) -> list[Interval]:
        if not self._suspended:
            return []
        self._suspended = False
        return self._switch(now_utc, now_monotonic, LOCKED if self._locked else None)

    def close(self, now_utc: datetime, now_monotonic: float) -> list[Interval]:
        """End the open interval at shutdown. The gap rule applies here as well."""
        return self._switch(now_utc, now_monotonic, None)

    def _switch(
        self, now_utc: datetime, now_monotonic: float, activity: str | None
    ) -> list[Interval]:
        """End the open interval now and start one without a process, if one is given."""
        now = self._not_before_last(now_utc)
        if self._is_gap(now_monotonic):
            closed = self._close_gap(now)
        else:
            closed = [self._close_at(now)] if self._open else []
        self._open = _OpenInterval(None, activity, now) if activity else None
        self._set_last(now, now_monotonic)
        return _without_empty(closed)

    def _set_last(self, now: datetime, now_monotonic: float) -> None:
        self._last_utc = now
        self._last_monotonic = now_monotonic

    def _is_gap(self, now_monotonic: float) -> bool:
        if self._last_utc is None:
            return False
        return now_monotonic - self._last_monotonic > self._gap_limit

    def _not_before_last(self, now_utc: datetime) -> datetime:
        return now_utc if self._last_utc is None else max(now_utc, self._last_utc)

    def _close_gap(self, now: datetime) -> list[Interval | None]:
        """End the open interval at the last sample and fill the time until now as passive."""
        before = self._close_at(self._last_utc) if self._open else None
        self._open = _OpenInterval(None, PASSIVE, self._last_utc)
        return [before, self._close_at(now)]

    def _close_at(self, end: datetime) -> Interval | None:
        """Clear the open interval. Returns None if it has no duration."""
        current = self._open
        self._open = None
        return _interval(current, end) if end > current.start else None


def _interval(current: _OpenInterval, end: datetime, status: str = CLOSED) -> Interval:
    return Interval(
        current.process_name, current.activity_type, current.start, end, status, current.site
    )


def _without_empty(intervals: list[Interval | None]) -> list[Interval]:
    return [interval for interval in intervals if interval]
