"""Computer runs, user sessions and tracker stops, derived from events and intervals.

Three different things: the computer is on (a run), a user is signed in (a session) and the
tracker is running (intervals). Pure functions without database access. Stored records are
only interpreted here, never changed.
"""

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise

from app.tracker.intervals import ACTIVE, ESTIMATED, IDLE, LOCKED, OPEN, Interval
from app.tracker.system_monitor import (
    CONSOLE,
    ENDSESSION,
    EVENTLOG,
    LOCK,
    LOGOFF,
    LOGON,
    OS_START,
    OS_STOP,
    RESUME,
    SHUTDOWN,
    SHUTDOWN_REQUEST,
    SUSPEND,
    UNEXPECTED_STOP,
    UNLOCK,
    StoredEvent,
)
from app.utils.time_utils import local_day_bounds

# Reasons without an exact time or cause. The others are texts from the event log.
UNEXPECTED = "unexpected"
UNKNOWN = "unknown"
UNKNOWN_SHUTDOWN = "shutdown or restart"

# A request only explains a shutdown that follows soon.
REQUEST_LIMIT = timedelta(minutes=5)
# How far the event log may be from the notification that the tracker received. Measured:
# the sign-out 7 to 9 seconds later and the type of the shutdown 16 seconds later.
MATCH_BEFORE = timedelta(seconds=10)
MATCH_AFTER = timedelta(seconds=60)
# An estimated interval ends at its last checkpoint, up to two minutes before the real end.
ESTIMATED_LIMIT = timedelta(minutes=3)


@dataclass(frozen=True)
class Span:
    """A computer run or a user session.

    start and end are None if they are unknown. first_known and last_known are always set:
    the first and last time at which it is known to have existed. end_reason is None while
    it is still in progress, and end is then the time of the report.
    """

    start: datetime | None
    first_known: datetime
    last_known: datetime
    end: datetime | None = None
    end_reason: str | None = None
    start_detail: str | None = None

    @property
    def seconds(self) -> float:
        return (self.last_known - self.first_known).total_seconds()

    @property
    def is_uncertain(self) -> bool:
        """The real duration can be longer."""
        return self.start is None or self.end is None


@dataclass(frozen=True)
class Sleep:
    start: datetime
    end: datetime | None  # None if no wake-up was recorded.


@dataclass(frozen=True)
class TrackerStop:
    time: datetime
    recorded_as: str
    reason: str


@dataclass(frozen=True)
class History:
    os_runs: list[Span]
    sessions: list[Span]
    sleeps: list[Sleep]
    locks: list[datetime]
    stops: list[TrackerStop]
    intervals: list[Interval]
    first_record: datetime | None  # When the tracker recorded for the first time ever.


@dataclass(frozen=True)
class DayReport:
    """Everything that overlaps a local day. Spans are whole, durations are clipped."""

    day: date
    os_runs: list[Span]
    sessions: list[Span]
    session_seconds: float
    session_uncertain: bool  # The real duration can be longer.
    # The part of the sessions since the first record, and how much of it was tracked.
    trackable_seconds: float
    trackable_uncertain: bool
    covered_seconds: float
    sleeps: list[Sleep]
    sleep_seconds: float
    sleep_uncertain: bool
    lock_count: int
    locked_seconds: float
    stops: list[TrackerStop]

    @property
    def sleep_count(self) -> int:
        return len(self.sleeps)

    @property
    def is_empty(self) -> bool:
        """Nothing is known about the day."""
        return not (self.os_runs or self.sleeps or self.lock_count or self.stops)


def build_history(
    events: Iterable[StoredEvent],
    intervals: list[Interval],
    now: datetime,
    first_record: datetime | None = None,
) -> History:
    """Interpret all events. Their order does not matter.

    first_record is needed if the intervals are only a part of the stored ones.
    """
    events = sorted(events, key=_time)
    # Other sources describe the same facts, but only while the tracker was running.
    logged = [event for event in events if event.source == EVENTLOG]
    runs = _find_os_runs(logged, events, intervals, now)
    return History(
        os_runs=runs,
        sessions=_find_sessions(logged, runs),
        sleeps=_find_sleeps(events),
        locks=_find_locks(events, intervals),
        stops=_find_stops(events, logged, intervals, runs),
        intervals=intervals,
        first_record=first_record
        or min((item.start_time_utc for item in intervals), default=None),
    )


def report_day(day: date, history: History) -> DayReport:
    start, end = local_day_bounds(day)

    def seconds(first: datetime, last: datetime) -> float:
        return max(0.0, (min(last, end) - max(first, start)).total_seconds())

    def overlaps(first: datetime, last: datetime) -> bool:
        return first < end and last >= start

    sessions = [s for s in history.sessions if overlaps(s.first_known, s.last_known)]
    sleeps = [s for s in history.sleeps if overlaps(s.start, s.end or s.start)]
    intervals = [i for i in history.intervals if overlaps(i.start_time_utc, i.end_time_utc)]
    # Before the first record there was no tracker that could have covered anything.
    first = history.first_record
    trackable = [s for s in sessions if first and s.last_known > first]
    return DayReport(
        day=day,
        os_runs=[run for run in history.os_runs if overlaps(run.first_known, run.last_known)],
        sessions=sessions,
        session_seconds=sum(seconds(s.first_known, s.last_known) for s in sessions),
        session_uncertain=any(s.is_uncertain for s in sessions),
        trackable_seconds=sum(
            seconds(max(s.first_known, first), s.last_known) for s in trackable
        ),
        # An unknown start does not matter if the first record is later.
        trackable_uncertain=any(
            s.end is None or (s.start is None and s.first_known > first) for s in trackable
        ),
        covered_seconds=sum(
            seconds(max(i.start_time_utc, s.first_known), min(i.end_time_utc, s.last_known))
            for s in sessions
            for i in intervals
        ),
        sleeps=sleeps,
        sleep_seconds=sum(seconds(s.start, s.end) for s in sleeps if s.end),
        sleep_uncertain=any(s.end is None for s in sleeps),
        lock_count=sum(start <= time < end for time in history.locks),
        locked_seconds=sum(
            seconds(i.start_time_utc, i.end_time_utc)
            for i in intervals
            if i.activity_type == LOCKED
        ),
        stops=[stop for stop in history.stops if start <= stop.time < end],
    )


@dataclass(frozen=True)
class CurrentStatus:
    """What is known about now. A start is None if it is unknown."""

    session_start: datetime | None = None
    session_locked: bool = False


def current_status(history: History) -> CurrentStatus:
    """The session in progress, from the stored records.

    A session is in progress if no end is known. Locked means that the newest interval is
    a locked one that is still open, so this needs a running tracker.
    """
    session = history.sessions[-1] if history.sessions else None
    if session is None or session.end_reason is not None:
        session = None
    newest = max(history.intervals, key=lambda item: item.start_time_utc, default=None)
    locked = bool(
        session and newest and newest.activity_type == LOCKED and newest.status == OPEN
    )
    return CurrentStatus(session_start=session.start if session else None, session_locked=locked)


def off_periods(history: History) -> list[tuple[datetime, datetime]]:
    """From each known stop of the computer to its next start.

    After an unexpected shutdown the stop is unknown, so there is no period.
    """
    return [
        (run.end, following.first_known)
        for run, following in pairwise(history.os_runs)
        if run.end is not None
    ]


def _find_os_runs(
    logged: list[StoredEvent],
    events: list[StoredEvent],
    intervals: list[Interval],
    now: datetime,
) -> list[Span]:
    runs: list[Span] = []
    request: StoredEvent | None = None
    for event in logged:
        time = event.time_utc
        if event.event_type == OS_START:
            if runs and runs[-1].end is None:
                runs[-1] = replace(runs[-1], end_reason=UNKNOWN)
            runs.append(Span(time, time, time, start_detail=event.detail))
            request = None
            continue
        if not runs:  # The log begins in the middle of a run.
            runs.append(Span(None, time, time))
        if event.event_type == UNEXPECTED_STOP:
            # Written after the next start, so it describes the run before the current one.
            if len(runs) > 1 and runs[-2].end is None:
                runs[-2] = replace(runs[-2], end_reason=UNEXPECTED)
        elif event.event_type == SHUTDOWN_REQUEST and event.detail:
            request = event
        elif event.event_type == OS_STOP and runs[-1].end is None:
            reason = event.detail or UNKNOWN_SHUTDOWN
            if not event.detail and request and time - request.time_utc <= REQUEST_LIMIT:
                reason = request.detail
            runs[-1] = replace(runs[-1], end=time, last_known=time, end_reason=reason)

    signs = sorted([_time(event) for event in events] + [i.end_time_utc for i in intervals])
    for index, run in enumerate(runs):
        if run.end is None and run.end_reason is None:
            runs[index] = replace(run, end=now, last_known=now)
        elif run.end is None:
            # The run's own first event is among the signs, so there is always one.
            next_sign = bisect_left(signs, runs[index + 1].first_known)
            runs[index] = replace(run, last_known=signs[next_sign - 1])
    return runs


def _find_sessions(logged: list[StoredEvent], runs: list[Span]) -> list[Span]:
    sessions = []
    for index, run in enumerate(runs):
        next_start = runs[index + 1].first_known if index + 1 < len(runs) else None
        start: datetime | None = None
        for event in _between(logged, run.first_known, next_start):
            time = event.time_utc
            if event.event_type == LOGON:
                if start:
                    sessions.append(Span(start, start, time, end_reason=UNKNOWN))
                start = time
            elif event.event_type == LOGOFF:
                sessions.append(Span(start, start or time, time, time, LOGOFF))
                start = None
        if start:  # Ended together with the run, or still in progress.
            sessions.append(replace(run, start=start, first_known=start, start_detail=None))
    return sessions


def _find_sleeps(events: list[StoredEvent]) -> list[Sleep]:
    """Only the first suspend and the first resume after it count.

    The tracker and the event log report the same sleep, and sleep can turn into hibernation.
    """
    sleeps = []
    start: datetime | None = None
    for event in events:
        if event.event_type == SUSPEND:
            start = start or event.time_utc
        elif start and event.event_type in (RESUME, OS_START):
            sleeps.append(Sleep(start, event.time_utc if event.event_type == RESUME else None))
            start = None
    if start:
        sleeps.append(Sleep(start, None))
    return sleeps


def _find_locks(events: list[StoredEvent], intervals: list[Interval]) -> list[datetime]:
    """Every lock event, and every start of the tracker on a locked screen.

    Windows reports only later locks to the tracker, so that start has no event, only a
    locked interval. If the screen was already known to be locked, it is the same lock.
    """
    steps = [(event.time_utc, event.event_type) for event in events]
    steps += [(item.start_time_utc, item.activity_type) for item in intervals]
    locks = []
    is_locked = False
    for time, kind in sorted(steps, key=lambda step: step[0]):  # Events first at equal times.
        if kind == LOCK or (kind == LOCKED and not is_locked):
            locks.append(time)
        if kind in (LOCK, LOCKED):
            is_locked = True
        elif kind in (UNLOCK, ACTIVE, IDLE, LOGON, LOGOFF, OS_START):
            is_locked = False
    return locks


def _find_stops(
    events: list[StoredEvent],
    logged: list[StoredEvent],
    intervals: list[Interval],
    runs: list[Span],
) -> list[TrackerStop]:
    stops = [
        TrackerStop(event.time_utc, event.event_type, _stop_reason(event, logged))
        for event in events
        if event.source in (ENDSESSION, CONSOLE)
    ]
    stops += [
        TrackerStop(i.end_time_utc, ESTIMATED, _estimated_reason(i, intervals, runs))
        for i in intervals
        if i.status == ESTIMATED
    ]
    return sorted(stops, key=lambda stop: stop.time)


def _stop_reason(stop: StoredEvent, logged: list[StoredEvent]) -> str:
    """Windows often closes the terminal first, so the tracker only sees a close request."""
    if stop.event_type == LOGOFF:
        return LOGOFF
    shutdown, logoff = None, None
    for event in _between(logged, stop.time_utc - MATCH_BEFORE, stop.time_utc + MATCH_AFTER):
        if event.event_type in (LOGON, OS_START):
            if event.time_utc > stop.time_utc:
                break  # What follows belongs to the next session.
            shutdown, logoff = None, None
        elif event.event_type == SHUTDOWN_REQUEST:
            shutdown = event.detail or shutdown
        elif event.event_type == OS_STOP:
            shutdown = event.detail or shutdown or UNKNOWN_SHUTDOWN
        elif event.event_type == LOGOFF:
            logoff = LOGOFF
    return shutdown or logoff or (UNKNOWN_SHUTDOWN if stop.event_type == SHUTDOWN else UNKNOWN)


def _estimated_reason(item: Interval, intervals: list[Interval], runs: list[Span]) -> str:
    """Only a tracker that ran until the computer stopped was ended by that stop."""
    end = item.end_time_utc
    run = next((run for run in reversed(runs) if run.first_known <= end), None)
    if run is None or run.end_reason is None:
        return UNKNOWN
    if any(end <= other.start_time_utc <= run.last_known for other in intervals):
        return UNKNOWN
    if run.end and not timedelta(0) <= run.end - end <= ESTIMATED_LIMIT:
        return UNKNOWN
    return run.end_reason


def _between(
    events: list[StoredEvent], first: datetime, before: datetime | None
) -> list[StoredEvent]:
    stop = len(events) if before is None else bisect_left(events, before, key=_time)
    return events[bisect_left(events, first, key=_time) : stop]


def _time(event: StoredEvent) -> datetime:
    return event.time_utc
