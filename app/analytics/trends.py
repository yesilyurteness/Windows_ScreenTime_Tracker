"""Calculations behind the Reports page. Pure functions on intervals and daily totals."""

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta, tzinfo

from app.analytics.sessions import History, report_day
from app.analytics.usage import DaySummary, summarize_day
from app.tracker.intervals import Interval
from app.utils.time_utils import local_day_bounds


@dataclass(frozen=True)
class PeriodReport:
    """Totals of several days. A value is None if there is nothing to calculate it from."""

    active_seconds: float
    recorded_days: int
    average_seconds: float | None  # Per day with a record.
    busiest: tuple[date, float] | None
    idle_share: float | None  # Of active and idle time.
    change: float | None  # Of the active time against the previous period. 0.1 is 10% more.


@dataclass(frozen=True)
class Coverage:
    covered_seconds: float
    session_seconds: float
    uncertain: bool  # The signed-in time can be longer.


def last_days(today: date, count: int) -> list[date]:
    """The given number of days up to and including today, oldest first."""
    return [today - timedelta(days=ago) for ago in reversed(range(count))]


def split_by_day(
    intervals: Iterable[Interval], days: Sequence[date], tz: tzinfo | None = None
) -> list[list[Interval]]:
    """The intervals that overlap each day. The days must follow one another."""
    bounds = [local_day_bounds(day, tz) for day in days]
    starts = [start for start, _ in bounds]
    groups: list[list[Interval]] = [[] for _ in days]
    for interval in intervals:
        first = max(0, bisect_right(starts, interval.start_time_utc) - 1)
        for index in range(first, len(days)):
            start, end = bounds[index]
            if start >= interval.end_time_utc:
                break
            if interval.start_time_utc < end:
                groups[index].append(interval)
    return groups


def summarize_days(
    intervals: Iterable[Interval], days: Sequence[date], tz: tzinfo | None = None
) -> list[DaySummary]:
    return [
        summarize_day(group, *local_day_bounds(day, tz))
        for day, group in zip(days, split_by_day(intervals, days, tz))
    ]


def average_active(summaries: Iterable[DaySummary]) -> tuple[float | None, int]:
    """Average active seconds of the days with a record, and the number of these days."""
    recorded = [summary.active_seconds for summary in summaries if summary.has_record]
    return (sum(recorded) / len(recorded) if recorded else None), len(recorded)


def report_period(
    days: Sequence[date], summaries: Sequence[DaySummary], previous: Iterable[DaySummary]
) -> PeriodReport:
    active = sum(summary.active_seconds for summary in summaries)
    idle = sum(summary.idle_seconds for summary in summaries)
    before = sum(summary.active_seconds for summary in previous)
    average, recorded = average_active(summaries)
    day, longest = max(
        ((day, summary.active_seconds) for day, summary in zip(days, summaries)),
        key=lambda item: item[1],
    )
    return PeriodReport(
        active_seconds=active,
        recorded_days=recorded,
        average_seconds=average,
        busiest=(day, longest) if longest else None,
        idle_share=idle / (active + idle) if active + idle else None,
        change=active / before - 1 if before else None,
    )


def period_coverage(days: Sequence[date], history: History) -> Coverage:
    """How much of the signed-in time the tracker covered, as in run.py --sessions."""
    reports = [
        report_day(day, replace(history, intervals=group))
        for day, group in zip(days, split_by_day(history.intervals, days))
    ]
    return Coverage(
        sum(report.covered_seconds for report in reports),
        sum(report.session_seconds for report in reports),
        any(report.session_uncertain for report in reports),
    )
