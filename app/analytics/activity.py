"""Calculations behind the Screen Time page. Pure functions on a list of intervals."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from typing import NamedTuple

from app.analytics.categories import SYSTEM
from app.analytics.usage import MIN_LISTED_SECONDS, SYSTEM_PROCESSES
from app.tracker.intervals import ACTIVE, IDLE, LOCKED, PASSIVE, Interval
from app.utils.time_utils import local_day_bounds

ASLEEP = "asleep"  # Asleep or off.
NO_RECORD = "none"
STATES = (ACTIVE, IDLE, LOCKED, ASLEEP, NO_RECORD)
# A shorter time without a record between two records is drawn as part of the one before.
STRIP_GAP_SECONDS = 120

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
class StripBlock:
    """A block as it is drawn: one state, possibly with short parts of others inside.

    parts: (state, seconds) of everything in the block, longest first.
    """

    state: str
    start: datetime
    end: datetime
    parts: tuple[tuple[str, float], ...]

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


class UsageRow(NamedTuple):
    """A known site of a browser, or a process. A browser's own row (site None) has only
    the time of its pages without a known site."""

    process: str
    site: str | None
    category: str
    seconds: float


@dataclass(frozen=True)
class PeriodUsage:
    """Active time of a period. Rows, system and short time add up to the categories.

    A known site counts in its own category, the rest of a browser in the browser's.
    """

    categories: dict[str, float]  # Longest first.
    applications: list[UsageRow]  # Sites and processes together, longest first.
    system_seconds: float
    # Sites and processes below MIN_LISTED_SECONDS, longest first.
    short_applications: list[UsageRow] = field(default_factory=list)
    # Processes with at least one known site in the period.
    site_processes: frozenset[str] = frozenset()

    @property
    def short_count(self) -> int:
        return len(self.short_applications)

    @property
    def short_seconds(self) -> float:
        return sum(row.seconds for row in self.short_applications)


def week_days(day: date) -> list[date]:
    """Monday to Sunday of the week that contains the day."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=offset) for offset in range(7)]


def hourly_categories(
    intervals: Iterable[Interval],
    day: date,
    category_of: Callable[..., str],
    tz: tzinfo | None = None,
) -> list[dict[str, float]]:
    """Active seconds by category for each hour of the local clock.

    If the clock is set back, the repeated hour can contain more than 60 minutes.
    """
    hours = [Counter() for _ in range(24)]
    for interval, start, end in _active(intervals, *local_day_bounds(day, tz)):
        category = category_of(interval.process_name, interval.site)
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


def strip_blocks(runs: list[StateRun], min_seconds: float) -> list[StripBlock]:
    """Simplify the states of a strip for drawing. The totals of the states do not change.

    Neighbours with the same state become one block. A time without a record shorter than
    STRIP_GAP_SECONDS between two records joins the block before it. A block shorter than
    min_seconds, which would be too narrow to see, joins its longer neighbour.
    """
    blocks: list[tuple[str, datetime, datetime, Counter]] = []
    for run in runs:
        if run.start >= run.end:
            continue
        blocks.append((run.state, run.start, run.end, Counter({run.state: run.seconds})))
    blocks = _join_same(blocks)

    for index in range(1, len(blocks) - 1):
        state, start, end, parts = blocks[index]
        if state == NO_RECORD and (end - start).total_seconds() < STRIP_GAP_SECONDS:
            before = blocks[index - 1]
            blocks[index] = (before[0], start, end, parts)
    blocks = _join_same(blocks)

    while len(blocks) > 1:
        lengths = [(end - start).total_seconds() for _, start, end, _ in blocks]
        shortest = min(range(len(blocks)), key=lengths.__getitem__)
        if lengths[shortest] >= min_seconds:
            break
        neighbours = [i for i in (shortest - 1, shortest + 1) if 0 <= i < len(blocks)]
        into = max(neighbours, key=lengths.__getitem__)
        first, last = sorted((shortest, into))
        parts = blocks[first][3] + blocks[last][3]
        joined = (blocks[into][0], blocks[first][1], blocks[last][2], parts)
        blocks[first : last + 1] = [joined]
        blocks = _join_same(blocks)

    return [
        StripBlock(state, start, end, tuple(sorted(parts.items(), key=lambda item: -item[1])))
        for state, start, end, parts in blocks
    ]


def _join_same(blocks: list) -> list:
    joined = []
    for block in blocks:
        if joined and joined[-1][0] == block[0]:
            state, start, _, parts = joined.pop()
            block = (state, start, block[2], parts + block[3])
        joined.append(block)
    return joined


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
    category_of: Callable[..., str],
) -> PeriodUsage:
    by_row, categories = Counter(), Counter()
    for interval, start, end in _active(intervals, start_utc, end_utc):
        seconds = (end - start).total_seconds()
        by_row[(interval.process_name, interval.site)] += seconds
        categories[category_of(interval.process_name, interval.site)] += seconds

    applications, system, short = [], 0.0, []
    for (process, site), seconds in by_row.most_common():
        if category_of(process) == SYSTEM:
            system += seconds
            continue
        row = UsageRow(process, site, category_of(process, site), seconds)
        (short if seconds < MIN_LISTED_SECONDS else applications).append(row)
    return PeriodUsage(
        dict(categories.most_common()),
        applications,
        system,
        short,
        frozenset(process for process, site in by_row if site is not None),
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
