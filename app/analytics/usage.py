"""Daily usage totals. Pure functions on a list of intervals, without database access."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from app.tracker.intervals import (
    ACTIVE,
    ESTIMATED,
    IDLE,
    LOCKED,
    OPEN,
    PASSIVE,
    UNKNOWN_PROCESS,
    Interval,
)

# Windows shell processes and undetected applications. Compared without case.
SYSTEM_PROCESSES = (
    UNKNOWN_PROCESS,
    "LockApp.exe",
    "SearchHost.exe",
    "StartMenuExperienceHost.exe",
    "ShellExperienceHost.exe",
    "ApplicationFrameHost.exe",
)
# Less active time than this in a day gets no row of its own. Applications below it are
# combined as other time. The report also applies it to the system and other rows.
MIN_LISTED_SECONDS = 60

_SYSTEM_NAMES = {name.lower() for name in SYSTEM_PROCESSES}


@dataclass(frozen=True)
class DaySummary:
    active_seconds: float = 0
    idle_seconds: float = 0
    passive_seconds: float = 0
    locked_seconds: float = 0
    # (process name, site, active seconds), longest first. A known site of a browser has a
    # row of its own; the row of the browser (site None) has the rest of its time. Contains
    # neither system nor other time.
    applications: list[tuple[str, str | None, float]] = field(default_factory=list)
    system_seconds: float = 0
    other_seconds: float = 0
    estimated_count: int = 0
    open_count: int = 0
    # Processes with at least one known site on the day.
    site_processes: frozenset[str] = frozenset()

    @property
    def has_record(self) -> bool:
        return bool(
            self.active_seconds + self.idle_seconds + self.passive_seconds + self.locked_seconds
        )


def summarize_day(
    intervals: Iterable[Interval], start_utc: datetime, end_utc: datetime
) -> DaySummary:
    """Sum the parts of the intervals that lie between start and end."""
    by_activity, by_row, by_status = Counter(), Counter(), Counter()
    for interval in intervals:
        if interval.end_time_utc <= start_utc or interval.start_time_utc >= end_utc:
            continue
        start = max(interval.start_time_utc, start_utc)
        seconds = (min(interval.end_time_utc, end_utc) - start).total_seconds()
        by_activity[interval.activity_type] += seconds
        by_status[interval.status] += 1
        if interval.activity_type == ACTIVE:
            by_row[(interval.process_name, interval.site)] += seconds

    applications, system, other = [], 0, 0
    for (name, site), seconds in by_row.most_common():
        if name.lower() in _SYSTEM_NAMES:
            system += seconds
        elif seconds < MIN_LISTED_SECONDS:
            other += seconds
        else:
            applications.append((name, site, seconds))

    return DaySummary(
        active_seconds=by_activity[ACTIVE],
        idle_seconds=by_activity[IDLE],
        passive_seconds=by_activity[PASSIVE],
        locked_seconds=by_activity[LOCKED],
        applications=applications,
        system_seconds=system,
        other_seconds=other,
        estimated_count=by_status[ESTIMATED],
        open_count=by_status[OPEN],
        site_processes=frozenset(name for name, site in by_row if site is not None),
    )
