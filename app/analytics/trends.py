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
    has_record: bool
    completed_days: int  # Days with a record, without today.
    average_seconds: float | None  # Per completed day.
    busiest: tuple[date, float] | None
    idle_share: float | None  # Of active and idle time.
    # Of the active time against the previous period. 0.1 is 10% more. None if fewer than
    # half of the previous days have a record.
    change: float | None


@dataclass(frozen=True)
class Coverage:
    covered_seconds: float
    trackable_seconds: float  # Signed in since the first record.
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


def average_active(
    days: Iterable[date], summaries: Iterable[DaySummary], today: date
) -> tuple[float | None, int]:
    """Average active seconds of the days with a record, and the number of these days.

    Today is left out, because it is not over yet.
    """
    completed = [
        summary.active_seconds
        for day, summary in zip(days, summaries)
        if summary.has_record and day != today
    ]
    return (sum(completed) / len(completed) if completed else None), len(completed)


def report_period(
    days: Sequence[date],
    summaries: Sequence[DaySummary],
    previous: Sequence[DaySummary],
    today: date,
) -> PeriodReport:
    active = sum(summary.active_seconds for summary in summaries)
    idle = sum(summary.idle_seconds for summary in summaries)
    before = sum(summary.active_seconds for summary in previous)
    comparable = 2 * sum(summary.has_record for summary in previous) >= len(previous)
    average, completed = average_active(days, summaries, today)
    day, longest = max(
        ((day, summary.active_seconds) for day, summary in zip(days, summaries)),
        key=lambda item: item[1],
    )
    return PeriodReport(
        active_seconds=active,
        has_record=any(summary.has_record for summary in summaries),
        completed_days=completed,
        average_seconds=average,
        busiest=(day, longest) if longest else None,
        idle_share=idle / (active + idle) if active + idle else None,
        change=active / before - 1 if comparable and before else None,
    )


def period_coverage(days: Sequence[date], history: History) -> Coverage:
    """How much of the signed-in time the tracker covered, as in run.py --sessions.

    The time before the first record does not count.
    """
    reports = [
        report_day(day, replace(history, intervals=group))
        for day, group in zip(days, split_by_day(history.intervals, days))
    ]
    return Coverage(
        sum(report.covered_seconds for report in reports),
        sum(report.trackable_seconds for report in reports),
        any(report.trackable_uncertain for report in reports),
    )
