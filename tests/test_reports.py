from datetime import date

import pytest

from app.analytics.reports import format_duration, format_summary
from app.analytics.usage import DaySummary

DAY = date(2026, 1, 5)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0 min"),
        (0.4, "<1 min"),
        (59.9, "<1 min"),
        (60, "1 min"),
        (89, "1 min"),
        (91, "2 min"),
        (3569, "59 min"),
        (3599, "1 h 0 min"),
        (4980, "1 h 23 min"),
        (86_400, "24 h 0 min"),
    ],
)
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected


def test_format_summary():
    summary = DaySummary(
        active_seconds=11_100,
        idle_seconds=2460,
        passive_seconds=3900,
        locked_seconds=720,
        applications=[("Code.exe", 7260), ("chrome.exe", 3480)],
        system_seconds=300,
        other_seconds=60,
        estimated_count=2,
        open_count=1,
    )
    assert format_summary(DAY, summary).splitlines() == [
        "Summary for 2026-01-05",
        "",
        "Active   3 h 5 min",
        "Idle     41 min",
        "Passive  1 h 5 min",
        "Locked   12 min",
        "",
        "Active time by application",
        "Code.exe    2 h 1 min",
        "chrome.exe  58 min",
        "System      5 min",
        "Other       1 min",
        "",
        "2 interval(s) estimated after an unexpected stop",
        "1 interval(s) still open, counted up to the last checkpoint",
    ]


def test_format_summary_of_an_empty_day():
    assert format_summary(DAY, DaySummary()).splitlines() == [
        "Summary for 2026-01-05",
        "",
        "Active   0 min",
        "Idle     0 min",
        "Passive  0 min",
        "Locked   0 min",
        "",
        "No active time recorded.",
    ]


@pytest.mark.parametrize(
    ("seconds", "rows"),
    [
        (0, ["a.exe  10 min"]),
        (59.9, ["a.exe  10 min"]),
        (60, ["a.exe   10 min", "System  1 min", "Other   1 min"]),
    ],
)
def test_system_and_other_are_listed_from_one_minute(seconds, rows):
    summary = DaySummary(
        active_seconds=600 + 2 * seconds,
        applications=[("a.exe", 600)],
        system_seconds=seconds,
        other_seconds=seconds,
    )
    lines = format_summary(DAY, summary).splitlines()
    assert lines[7:] == ["Active time by application", *rows]
    # Hidden rows still count in the total.
    assert lines[2] == f"Active   {format_duration(600 + 2 * seconds)}"


def test_system_and_other_are_hidden_independently():
    text = format_summary(
        DAY, DaySummary(active_seconds=119.9, system_seconds=59.9, other_seconds=60)
    )
    assert "Other  1 min" in text and "System" not in text


def test_active_time_without_any_listed_row_is_not_reported_as_missing():
    summary = DaySummary(active_seconds=80, system_seconds=40, other_seconds=40)
    lines = format_summary(DAY, summary).splitlines()
    assert lines[2] == "Active   1 min"
    assert lines[7:] == ["No application reached one minute of active time."]
