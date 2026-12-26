from datetime import datetime, timedelta, timezone

import pytest

from app.analytics.usage import SYSTEM_PROCESSES, DaySummary, summarize_day
from app.tracker.intervals import Interval

START = datetime(2026, 1, 5, 21, 0, tzinfo=timezone.utc)  # Midnight at UTC+3.
END = START + timedelta(days=1)


def interval(start, duration, process="chrome.exe", activity="active", status="closed"):
    """Start and duration in seconds, relative to the start of the day."""
    begin = START + timedelta(seconds=start)
    return Interval(process, activity, begin, begin + timedelta(seconds=duration), status)


def summarize(*intervals):
    return summarize_day(intervals, START, END)


def test_empty_day():
    assert summarize() == DaySummary(
        active_seconds=0,
        idle_seconds=0,
        passive_seconds=0,
        locked_seconds=0,
        applications=[],
        system_seconds=0,
        other_seconds=0,
        estimated_count=0,
        open_count=0,
    )


def test_applications_are_summed_and_sorted_descending():
    summary = summarize(
        interval(0, 100),
        interval(100, 300, "Code.exe"),
        interval(400, 150),
    )
    assert summary.applications == [("Code.exe", None, 300), ("chrome.exe", None, 250)]
    assert summary.active_seconds == 550


def test_idle_passive_and_locked_are_not_added_to_active_time():
    summary = summarize(
        interval(0, 100),
        interval(100, 1000, activity="idle"),
        interval(1100, 5000, None, "passive"),
        interval(6100, 700, None, "locked"),
    )
    assert summary.applications == [("chrome.exe", None, 100)]
    assert summary.active_seconds == 100
    assert summary.idle_seconds == 1000
    assert summary.passive_seconds == 5000
    assert summary.locked_seconds == 700
    assert summary.system_seconds == summary.other_seconds == 0


def test_interval_over_midnight_is_split_between_days():
    over_midnight = interval(-600, 1500)
    yesterday = summarize_day([over_midnight], START - timedelta(days=1), START)
    assert yesterday.active_seconds == 600
    assert summarize(over_midnight).active_seconds == 900


def test_interval_longer_than_the_day_is_clipped_on_both_sides():
    assert summarize(interval(-100, 200_000, None, "passive")).passive_seconds == 86_400


def test_intervals_outside_the_day_are_ignored():
    before = interval(-100, 100, status="estimated")
    after = interval(86_400, 100, status="open")
    assert summarize(before, after) == summarize()


def test_system_processes_are_grouped_ignoring_case():
    names = [*SYSTEM_PROCESSES, "LOCKAPP.EXE"]
    summary = summarize(*(interval(i * 10, 10, name) for i, name in enumerate(names)))
    assert summary.applications == []
    assert summary.other_seconds == 0
    assert summary.system_seconds == 10 * len(names)


def test_system_process_list():
    assert {name.lower() for name in SYSTEM_PROCESSES} == {
        "unknown",
        "lockapp.exe",
        "searchhost.exe",
        "startmenuexperiencehost.exe",
        "shellexperiencehost.exe",
        "applicationframehost.exe",
    }


def test_applications_under_one_minute_are_other():
    summary = summarize(
        interval(0, 60, "exact.exe"),
        interval(100, 59.9, "short.exe"),
        interval(200, 5, "tiny.exe"),
        # Two short intervals reach the limit together: the daily total counts.
        interval(300, 30, "twice.exe"),
        interval(400, 31, "twice.exe"),
    )
    assert summary.applications == [("twice.exe", None, 61), ("exact.exe", None, 60)]
    assert summary.other_seconds == pytest.approx(64.9)
    assert summary.active_seconds == pytest.approx(185.9)


def test_estimated_and_open_intervals_count_and_are_reported():
    summary = summarize(
        interval(0, 100, status="estimated"),
        interval(100, 0, status="estimated"),  # Stopped before the first checkpoint.
        interval(200, 100, status="open"),
    )
    assert summary.active_seconds == 200
    assert (summary.estimated_count, summary.open_count) == (2, 1)
