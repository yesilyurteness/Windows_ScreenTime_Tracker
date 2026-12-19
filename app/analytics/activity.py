"""Calculations behind the Screen Time page. Pure functions on a list of intervals."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from app.analytics.categories import SYSTEM
from app.analytics.usage import MIN_LISTED_SECONDS, SYSTEM_PROCESSES
from app.tracker.intervals import ACTIVE, IDLE, LOCKED, PASSIVE, Interval
from app.utils.time_utils import local_day_bounds

ASLEEP = "asleep"  # Asleep or off.
NO_RECORD = "none"
STATES = (ACTIVE, IDLE, LOCKED, ASLEEP, NO_RECORD)

# Passed on the way from one application to another. explorer.exe is also the taskbar and
# the desktop. It is skipped only here: as File Explorer it is a normal application.
_NOT_A_SWITCH = {name.lower() for name in (*SYSTEM_PROCESSES, "explorer.exe")}


@dataclass(frozen=True)
class StateRun:
    state: str
    start: datetime
    end: datetime

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True)
class PeriodUsage:
    """Active time of a period. Applications, system and short time add up to the categories."""

    categories: dict[str, float]  # Longest first. Every application counts in its category.
    applications: list[tuple[str, str, float]]  # (process, category, seconds), longest first.
    system_seconds: float
    short_count: int  # Applications below MIN_LISTED_SECONDS.
    short_seconds: float


def week_days(day: date) -> list[date]:
    """Monday to Sunday of the week that contains the day."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=offset) for offset in range(7)]


def hourly_categories(
    intervals: Iterable[Interval],
    day: date,
    category_of: Callable[[str], str],
    tz: tzinfo | None = None,
) -> list[dict[str, float]]:
    """Active seconds by category for each hour of the local clock.

    If the clock is set back, the repeated hour can contain more than 60 minutes.
    """
    hours = [Counter() for _ in range(24)]
    for interval, start, end in _active(intervals, *local_day_bounds(day, tz)):
        category = category_of(interval.process_name)
        while start < end:
            local = start.astimezone(tz)
            passed = timedelta(
                minutes=local.minute, seconds=local.second, microseconds=local.microsecond
            )
            stop = min(end, start + timedelta(hours=1) - passed)
            hours[local.hour][category] += (stop - start).total_seconds()
            start = stop
    return [dict(hour) for hour in hours]


def day_states(
    intervals: Iterable[Interval],
    off_periods: Iterable[tuple[datetime, datetime]],
    start_utc: datetime,
    end_utc: datetime,
) -> list[StateRun]:
    """What the computer did from start to end, without gaps and in time order.

    Time without an interval counts as off only within an off period. Everything else is
    "no record", because it is not known.
    """
    runs: list[StateRun] = []

    def add(state: str, start: datetime, end: datetime) -> None:
        if start >= end:
            return
        if runs and runs[-1].state == state:
            start = runs.pop().start
        runs.append(StateRun(state, start, end))

    def fill(start: datetime, end: datetime) -> None:
        for off_start, off_end in sorted(off_periods):
            if off_end > start and off_start < end:
                add(NO_RECORD, start, off_start)
                add(ASLEEP, max(start, off_start), min(end, off_end))
                start = max(start, min(end, off_end))
        add(NO_RECORD, start, end)

    off_periods = list(off_periods)
    known = start_utc
    for interval, start, end in _clipped(intervals, start_utc, end_utc):
        fill(known, start)
        state = ASLEEP if interval.activity_type == PASSIVE else interval.activity_type
        add(state, max(start, known), end)
        known = max(known, end)
    fill(known, end_utc)
    return runs


def app_switches(intervals: Iterable[Interval], start_utc: datetime, end_utc: datetime) -> int:
    """How often another application became active. Windows shell processes do not count."""
    count, last = 0, None
    for interval, _, _ in _active(intervals, start_utc, end_utc):
        process = interval.process_name.lower()
        if process in _NOT_A_SWITCH:
            continue
        count += last is not None and process != last
        last = process
    return count


def period_usage(
    intervals: Iterable[Interval],
    start_utc: datetime,
    end_utc: datetime,
    category_of: Callable[[str], str],
) -> PeriodUsage:
    processes = Counter()
    for interval, start, end in _active(intervals, start_utc, end_utc):
        processes[interval.process_name] += (end - start).total_seconds()

    categories = Counter()
    applications, system, short = [], 0.0, []
    for process, seconds in processes.most_common():
        category = category_of(process)
        categories[category] += seconds
        if category == SYSTEM:
            system += seconds
        elif seconds < MIN_LISTED_SECONDS:
            short.append(seconds)
        else:
            applications.append((process, category, seconds))
    return PeriodUsage(
        dict(categories.most_common()), applications, system, len(short), sum(short)
    )


def _active(
    intervals: Iterable[Interval], start_utc: datetime, end_utc: datetime
) -> Iterator[tuple[Interval, datetime, datetime]]:
    for item in _clipped(intervals, start_utc, end_utc):
        if item[0].activity_type == ACTIVE:
            yield item


def _clipped(
    intervals: Iterable[Interval], start_utc: datetime, end_utc: datetime
) -> Iterator[tuple[Interval, datetime, datetime]]:
    """Intervals inside the window with their start and end in it, in the given order."""
    for interval in intervals:
        start = max(interval.start_time_utc, start_utc)
        end = min(interval.end_time_utc, end_utc)
        if start < end:
            yield interval, start, end
