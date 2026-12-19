from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics.sessions import build_history
from app.analytics.trends import (
    average_active,
    last_days,
    period_coverage,
    report_period,
    split_by_day,
    summarize_days,
)
from app.analytics.usage import DaySummary, summarize_day
from app.tracker.intervals import Interval
from app.tracker.system_monitor import EVENTLOG, LOGOFF, LOGON, OS_START, OS_STOP, StoredEvent
from app.utils.time_utils import local_day_bounds

DAYS = [date(2026, 1, 5) + timedelta(days=offset) for offset in range(3)]
LATER = date(2026, 2, 1)


def at(text, day=5):
    return datetime.fromisoformat(f"2026-01-{day:02} {text}").astimezone(timezone.utc)


def used(start, end, activity="active"):
    return Interval("Code.exe" if activity != "locked" else None, activity, start, end)


def test_period_ends_today():
    assert last_days(date(2026, 1, 2), 3) == [
        date(2025, 12, 31),
        date(2026, 1, 1),
        date(2026, 1, 2),
    ]


def test_intervals_are_split_by_day():
    night = used(at("23:00"), at("01:00", 6))
    long = used(at("12:00", 4), at("12:00", 7))
    exact = used(at("00:00", 6), at("00:00", 7))
    outside = [used(at("08:00", 4), at("09:00", 4)), used(at("08:00", 8), at("09:00", 8))]
    assert split_by_day([night, long, exact, *outside], DAYS) == [
        [night, long],
        [night, long, exact],
        [long],
    ]


def test_daily_totals_equal_those_of_single_days():
    intervals = [
        used(at("23:00"), at("01:00", 6)),
        used(at("09:00", 6), at("09:30", 6), "idle"),
        used(at("10:00", 7), at("10:05", 7), "locked"),
    ]
    assert summarize_days(intervals, DAYS) == [
        summarize_day(intervals, *local_day_bounds(day)) for day in DAYS
    ]


def test_day_with_a_clock_change():
    berlin = ZoneInfo("Europe/Berlin")
    days = [date(2026, 3, 28), date(2026, 3, 29), date(2026, 3, 30)]
    whole = used(
        local_day_bounds(days[0], berlin)[0], local_day_bounds(days[-1], berlin)[1]
    )
    hours = [day.active_seconds / 3600 for day in summarize_days([whole], days, berlin)]
    assert hours == [24, 23, 24]


def test_average_ignores_days_without_a_record():
    summaries = [
        DaySummary(active_seconds=3600),
        DaySummary(),
        DaySummary(locked_seconds=60),  # Recorded, but not used.
    ]
    assert average_active(DAYS, summaries, LATER) == (1800, 2)
    assert average_active(DAYS[:1], [DaySummary()], LATER) == (None, 0)


def test_average_leaves_out_today():
    summaries = [DaySummary(active_seconds=3600), DaySummary(), DaySummary(active_seconds=60)]
    assert average_active(DAYS, summaries, DAYS[-1]) == (3600, 1)
    report = report_period(DAYS, [DaySummary(), DaySummary(), DaySummary(60)], [], DAYS[-1])
    assert (report.average_seconds, report.completed_days) == (None, 0)
    assert report.has_record and report.active_seconds == 60


@pytest.mark.parametrize(
    ("length", "recorded", "compared"),
    [(7, 3, False), (7, 4, True), (30, 14, False), (30, 15, True), (90, 44, False), (90, 45, True)],
)
def test_change_needs_records_on_half_of_the_previous_days(length, recorded, compared):
    previous = [DaySummary(3600)] * recorded + [DaySummary()] * (length - recorded)
    days = last_days(LATER, length)
    report = report_period(days, [DaySummary(3600)] * length, previous, LATER)
    assert (report.change is not None) == compared


def test_change_needs_active_time_in_the_previous_period():
    previous = [DaySummary(locked_seconds=60)] * 3
    assert report_period(DAYS, [DaySummary(3600)] * 3, previous, LATER).change is None


def test_period_report():
    current = [DaySummary(active_seconds=3600, idle_seconds=1200), DaySummary(), DaySummary(7200)]
    report = report_period(DAYS, current, [DaySummary(active_seconds=7200)], LATER)
    assert report.active_seconds == 10800
    assert (report.average_seconds, report.completed_days) == (5400, 2)
    assert report.busiest == (DAYS[2], 7200)
    assert report.idle_share == pytest.approx(0.1)
    assert report.change == pytest.approx(0.5)


def test_period_without_anything_to_compare():
    report = report_period(DAYS, [DaySummary()] * 3, [], LATER)
    assert (report.active_seconds, report.completed_days) == (0, 0)
    assert not report.has_record
    assert report.average_seconds is report.busiest is report.idle_share is report.change is None


def test_coverage_adds_up_the_days():
    def event(kind, time):
        return StoredEvent(kind, time, EVENTLOG)

    events = [
        event(OS_START, at("08:00")),
        event(LOGON, at("08:00")),
        event(LOGOFF, at("12:00")),
        event(OS_STOP, at("12:00")),
        event(OS_START, at("08:00", 6)),
        event(LOGON, at("08:00", 6)),
        event(LOGOFF, at("12:00", 6)),
        event(OS_STOP, at("12:00", 6)),
    ]
    intervals = [used(at("09:00"), at("12:00")), used(at("09:00", 6), at("10:00", 6))]
    coverage = period_coverage(DAYS, build_history(events, intervals, at("12:00", 8)))
    assert coverage.trackable_seconds == 7 * 3600  # Not the hour before the first record.
    assert coverage.covered_seconds == 4 * 3600
    assert not coverage.uncertain
