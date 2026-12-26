from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics.activity import (
    ASLEEP,
    NO_RECORD,
    StateRun,
    app_switches,
    strip_blocks,
    day_states,
    hourly_categories,
    period_usage,
    week_days,
)
from app.analytics.categories import CategoryMap
from app.analytics.usage import MIN_LISTED_SECONDS, summarize_day
from app.tracker.intervals import Interval
from app.utils.time_utils import local_day_bounds

DAY = date(2026, 1, 5)
MAPPING = CategoryMap({"code.exe": "Development", "chrome.exe": "Browser", "lockapp.exe": "System"})


def at(text, day=5):
    return datetime.fromisoformat(f"2026-01-{day:02} {text}").astimezone(timezone.utc)


def used(start, end, process="Code.exe", activity="active", day=5, end_day=None):
    process = process if activity in ("active", "idle") else None
    return Interval(process, activity, at(start, day), at(end, end_day or day))


def states(intervals, off=(), until=None):
    start, end = local_day_bounds(DAY)
    runs = day_states(intervals, off, start, until or end)
    return [
        (run.state, f"{run.start.astimezone():%H:%M}", f"{run.end.astimezone():%H:%M}")
        for run in runs
    ]


# Hour x category


def test_interval_is_split_at_hours():
    hours = hourly_categories([used("09:50", "11:05")], DAY, MAPPING.category_of)
    assert len(hours) == 24
    assert hours[9] == {"Development": 600}
    assert hours[10] == {"Development": 3600}
    assert hours[11] == {"Development": 300}
    assert hours[8] == {}


def test_interval_is_split_at_midnight():
    night = used("23:50", "00:20", end_day=6)
    assert hourly_categories([night], DAY, MAPPING.category_of)[23] == {"Development": 600}
    next_day = hourly_categories([night], date(2026, 1, 6), MAPPING.category_of)
    assert next_day[0] == {"Development": 1200}
    assert next_day[23] == {}


def test_hours_contain_active_time_only_and_add_up_categories():
    hours = hourly_categories(
        [
            used("09:00", "09:10"),
            used("09:10", "09:30", activity="idle"),
            used("09:30", "09:40", activity="locked"),
            used("09:40", "09:45", "chrome.exe"),
            used("09:45", "09:50", "CODE.EXE"),
        ],
        DAY,
        MAPPING.category_of,
    )
    assert hours[9] == {"Development": 900, "Browser": 300}


def test_hours_follow_the_local_clock_on_a_day_with_25_hours():
    zone = ZoneInfo("Europe/Berlin")
    day = date(2026, 10, 25)
    start, end = local_day_bounds(day, zone)
    hours = hourly_categories(
        [Interval("Code.exe", "active", start, end)], day, MAPPING.category_of, zone
    )
    assert hours[2] == {"Development": 7200}
    assert sum(sum(hour.values()) for hour in hours) == 25 * 3600


# State strip


def test_states_fill_the_whole_day():
    assert states(
        [
            used("08:00", "09:00"),
            used("09:00", "09:10", activity="idle"),
            used("09:10", "10:00", activity="locked"),
            used("10:00", "11:00", activity="passive"),
            used("12:00", "13:00"),
        ]
    ) == [
        (NO_RECORD, "00:00", "08:00"),
        ("active", "08:00", "09:00"),
        ("idle", "09:00", "09:10"),
        ("locked", "09:10", "10:00"),
        (ASLEEP, "10:00", "11:00"),
        (NO_RECORD, "11:00", "12:00"),
        ("active", "12:00", "13:00"),
        (NO_RECORD, "13:00", "00:00"),
    ]


def test_application_changes_do_not_split_a_state():
    items = [used("08:00", "09:00"), used("09:00", "10:00", "chrome.exe")]
    assert states(items)[1] == ("active", "08:00", "10:00")


def test_states_are_clipped_to_the_day():
    items = [used("22:00", "01:00", day=4, end_day=5), used("23:00", "02:00", end_day=6)]
    assert states(items) == [
        ("active", "00:00", "01:00"),
        (NO_RECORD, "01:00", "23:00"),
        ("active", "23:00", "00:00"),
    ]


def test_time_after_until_is_left_out():
    assert states([used("08:00", "09:00")], until=at("09:30"))[-1] == (
        NO_RECORD,
        "09:00",
        "09:30",
    )
    assert states([], until=local_day_bounds(DAY)[0]) == []


def test_a_gap_is_off_only_where_the_computer_was_certainly_off():
    off = [(at("20:00", 4), at("07:00"))]
    assert states([used("08:00", "09:00")], off)[:3] == [
        (ASLEEP, "00:00", "07:00"),
        (NO_RECORD, "07:00", "08:00"),
        ("active", "08:00", "09:00"),
    ]


def test_records_win_over_off_periods():
    off = [(at("08:30"), at("10:00"))]
    assert states([used("08:00", "09:00")], off)[1:3] == [
        ("active", "08:00", "09:00"),
        (ASLEEP, "09:00", "10:00"),
    ]


def test_sleep_and_shutdown_join():
    items = [used("08:00", "09:00", activity="passive")]
    assert states(items, [(at("09:00"), at("10:00"))])[1] == (ASLEEP, "08:00", "10:00")


def test_overlapping_intervals_are_not_counted_twice():
    """They occur if the clock was set back while the tracker was not running."""
    items = [used("08:00", "09:00"), used("08:30", "09:30", activity="idle")]
    assert states(items)[1:3] == [("active", "08:00", "09:00"), ("idle", "09:00", "09:30")]


# Application switches


def switches(*processes):
    items = []
    for index, process in enumerate(processes):
        activity = "idle" if process == "idle" else "active"
        items.append(used(f"09:{index:02}", f"09:{index + 1:02}", process, activity))
    return app_switches(items, *local_day_bounds(DAY))


@pytest.mark.parametrize(
    ("processes", "count"),
    [
        ((), 0),
        (("Code.exe",), 0),
        (("Code.exe", "chrome.exe", "Code.exe"), 2),
        (("Code.exe", "idle", "Code.exe"), 0),
        (("Code.exe", "idle", "chrome.exe"), 1),
        (("Code.exe", "CODE.EXE"), 0),
        (("Code.exe", "StartMenuExperienceHost.exe", "chrome.exe"), 1),
        (("Code.exe", "explorer.exe", "chrome.exe"), 1),
        (("Code.exe", "explorer.exe", "SearchHost.exe", "chrome.exe"), 1),
        (("Code.exe", "SearchHost.exe", "Code.exe"), 0),
        (("unknown", "Code.exe", "LockApp.exe"), 0),
    ],
)
def test_app_switches(processes, count):
    assert switches(*processes) == count


def test_switches_count_only_inside_the_window():
    items = [used("22:00", "23:00", "chrome.exe", day=4), used("09:00", "10:00")]
    assert app_switches(items, *local_day_bounds(DAY)) == 0


# Week


@pytest.mark.parametrize("day", [date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 20)])
def test_week_runs_from_monday_to_sunday(day):
    assert week_days(day) == [date(2026, 12, 14) + timedelta(days=n) for n in range(7)]


def test_week_across_the_end_of_the_year():
    days = week_days(date(2027, 1, 1))
    assert (days[0], days[-1]) == (date(2026, 12, 28), date(2027, 1, 3))


# Totals of a period


def test_period_is_clipped_and_sorted():
    items = [used("23:00", "01:00", day=4, end_day=5), used("10:00", "13:00", "chrome.exe")]
    usage = period_usage(items, *local_day_bounds(DAY), MAPPING.category_of)
    assert usage.applications == [
        ("chrome.exe", None, "Browser", 3 * 3600),
        ("Code.exe", None, "Development", 3600),
    ]
    assert list(usage.categories) == ["Browser", "Development"]


def test_short_code_exe_stays_in_development():
    usage = period_usage([used("09:00", "09:00:30")], *local_day_bounds(DAY), MAPPING.category_of)
    assert usage.categories == {"Development": 30}
    assert usage.applications == []
    assert (usage.short_count, usage.short_seconds) == (1, 30)


def test_threshold_applies_to_the_period():
    short = timedelta(seconds=MIN_LISTED_SECONDS / 2)
    items = [
        Interval("Code.exe", "active", at("09:00", day), at("09:00", day) + short) for day in (5, 6)
    ]
    start, end = local_day_bounds(DAY)
    assert period_usage(items, start, end, MAPPING.category_of).short_count == 1
    both = period_usage(items, start, end + timedelta(days=1), MAPPING.category_of)
    assert [row[0] for row in both.applications] == ["Code.exe"]


def test_system_time_is_neither_an_application_nor_short():
    usage = period_usage(
        [used("09:00", "09:00:20", "LockApp.exe")], *local_day_bounds(DAY), MAPPING.category_of
    )
    assert usage.applications == []
    assert (usage.system_seconds, usage.short_count) == (20, 0)
    assert usage.categories == {"System": 20}


def test_all_views_have_the_same_total():
    items = [
        used("22:30", "00:40", day=4, end_day=5),
        used("08:10", "08:10:20", "tiny.exe"),
        used("08:59:50", "09:00:10", "small.exe"),
        used("09:10", "11:45", "chrome.exe"),
        used("12:00", "12:00:30", "LockApp.exe"),
        used("13:00", "14:00", activity="idle"),
        used("23:30", "00:30", end_day=6),
    ]
    start, end = local_day_bounds(DAY)
    usage = period_usage(items, start, end, MAPPING.category_of)
    hours = hourly_categories(items, DAY, MAPPING.category_of)
    listed = sum(row.seconds for row in usage.applications)
    total = summarize_day(items, start, end).active_seconds
    assert total == 40 * 60 + 20 + 20 + 155 * 60 + 30 + 30 * 60
    assert sum(sum(hour.values()) for hour in hours) == total
    assert sum(usage.categories.values()) == total
    assert listed + usage.system_seconds + usage.short_seconds == total
    for category, seconds in usage.categories.items():
        assert sum(hour.get(category, 0) for hour in hours) == seconds


# Strip blocks: only the drawing is simplified


def run(state, start, end):
    return StateRun(state, at(start), at(end))


def blocks(runs, min_seconds=0):
    return [
        (block.state, f"{block.start.astimezone():%H:%M}", f"{block.end.astimezone():%H:%M}")
        for block in strip_blocks(runs, min_seconds)
    ]


def test_neighbours_with_the_same_state_become_one_block():
    runs = [run("active", "09:00", "09:10"), run("active", "09:10", "09:30")]
    assert blocks(runs) == [("active", "09:00", "09:30")]


def test_short_time_without_record_joins_the_block_before():
    runs = [
        run("active", "09:00", "09:10"),
        run(NO_RECORD, "09:10", "09:11"),
        run("active", "09:11", "09:30"),
        run(NO_RECORD, "09:30", "09:32"),  # Two minutes are not short.
        run("idle", "09:32", "09:40"),
    ]
    assert blocks(runs) == [
        ("active", "09:00", "09:30"),
        (NO_RECORD, "09:30", "09:32"),
        ("idle", "09:32", "09:40"),
    ]


def test_time_without_record_at_the_edges_is_kept():
    runs = [run(NO_RECORD, "00:00", "00:01"), run("active", "00:01", "09:00")]
    assert blocks(runs) == [(NO_RECORD, "00:00", "00:01"), ("active", "00:01", "09:00")]


def test_narrow_block_joins_the_longer_neighbour_and_keeps_its_parts():
    runs = [
        run("active", "14:02", "14:20"),
        run("idle", "14:20", "14:22"),
        run("active", "14:22", "14:31"),
        run("locked", "14:31", "14:32"),
        run("asleep", "14:32", "14:40"),
    ]
    found = strip_blocks(runs, min_seconds=180)
    # The locked minute lies between 29 active and 8 asleep minutes, so it joins the first.
    assert blocks(runs, min_seconds=180) == [
        ("active", "14:02", "14:32"),
        ("asleep", "14:32", "14:40"),
    ]
    assert found[0].parts == (("active", 27 * 60), ("idle", 2 * 60), ("locked", 60))
    assert found[1].parts == (("asleep", 8 * 60),)


def test_simplified_blocks_keep_every_second():
    runs = [run("active" if i % 2 else "idle", f"09:{i:02}", f"09:{i + 1:02}") for i in range(30)]
    found = strip_blocks(runs, min_seconds=600)
    assert found[0].start == runs[0].start and found[-1].end == runs[-1].end
    assert sum(sum(seconds for _, seconds in block.parts) for block in found) == 30 * 60
    assert all(block.seconds >= 600 for block in found)
    assert all(a.state != b.state for a, b in zip(found, found[1:]))


def test_a_single_short_block_stays():
    assert blocks([run("active", "09:00", "09:01")], min_seconds=600) == [
        ("active", "09:00", "09:01")
    ]


def test_no_runs_give_no_blocks():
    assert strip_blocks([], 60) == []


# Sites


SITE_MAPPING = CategoryMap(
    MAPPING.categories, site_categories={"YouTube": "Social media", "ChatGPT": "AI"}
)


def on(start, end, site=None, process="chrome.exe"):
    return Interval(process, "active", at(start), at(end), site=site)


def test_known_site_decides_the_category():
    assert SITE_MAPPING.category_of("chrome.exe", "YouTube") == "Social media"
    assert SITE_MAPPING.category_of("chrome.exe", None) == "Browser"
    assert SITE_MAPPING.category_of("chrome.exe", "Removed site") == "Browser"
    assert SITE_MAPPING.category_of("Code.exe") == "Development"


def test_sites_are_rows_and_the_browser_keeps_the_rest():
    items = [
        on("09:00", "09:30", "YouTube"),
        on("09:30", "09:40"),
        on("09:40", "10:00", "ChatGPT"),
        on("10:00", "10:05", "YouTube"),
        used("11:00", "11:25"),
    ]
    usage = period_usage(items, *local_day_bounds(DAY), SITE_MAPPING.category_of)
    assert usage.categories == {
        "Social media": 2100,
        "Development": 1500,
        "AI": 1200,
        "Browser": 600,
    }
    assert usage.applications == [
        ("chrome.exe", "YouTube", "Social media", 2100),
        ("Code.exe", None, "Development", 1500),
        ("chrome.exe", "ChatGPT", "AI", 1200),
        ("chrome.exe", None, "Browser", 600),
    ]
    assert usage.site_processes == {"chrome.exe"}


def test_processes_without_sites_are_not_site_processes():
    usage = period_usage([used("09:00", "10:00")], *local_day_bounds(DAY), SITE_MAPPING.category_of)
    assert usage.site_processes == frozenset()


def test_short_sites_and_apps_are_combined():
    items = [
        on("09:00", "09:30"),
        on("09:30", "09:30:40", "YouTube"),
        used("10:00", "10:00:20", "x.exe"),
        on("10:01", "10:01:10", "ChatGPT"),
    ]
    usage = period_usage(items, *local_day_bounds(DAY), SITE_MAPPING.category_of)
    assert usage.applications == [("chrome.exe", None, "Browser", 1800)]
    assert usage.short_applications == [
        ("chrome.exe", "YouTube", "Social media", 40),
        ("x.exe", None, "Other", 20),
        ("chrome.exe", "ChatGPT", "AI", 10),
    ]
    assert (usage.short_count, usage.short_seconds) == (3, 70)
    assert usage.site_processes == {"chrome.exe"}


def test_hours_use_the_category_of_the_site():
    hours = hourly_categories([on("09:00", "09:30", "YouTube")], DAY, SITE_MAPPING.category_of)
    assert hours[9] == {"Social media": 1800}


def test_short_applications_are_listed_with_category():
    items = [used("09:00", "10:00"), on("10:00", "10:00:20"), used("10:01", "10:01:30", "x.exe")]
    usage = period_usage(items, *local_day_bounds(DAY), MAPPING.category_of)
    assert usage.short_applications == [
        ("x.exe", None, "Other", 30),
        ("chrome.exe", None, "Browser", 20),
    ]
    assert (usage.short_count, usage.short_seconds) == (2, 50)


def test_a_change_of_site_is_not_an_app_switch():
    items = [
        on("09:00", "09:10", "YouTube"),
        on("09:10", "09:20", "ChatGPT"),
        on("09:20", "09:30"),
        used("09:30", "09:40"),
    ]
    assert app_switches(items, *local_day_bounds(DAY)) == 1


def test_day_summary_lists_sites_as_rows():
    items = [on("09:00", "09:30", "YouTube"), on("09:30", "09:40"), used("10:00", "11:00")]
    summary = summarize_day(items, *local_day_bounds(DAY))
    assert summary.applications == [
        ("Code.exe", None, 3600),
        ("chrome.exe", "YouTube", 1800),
        ("chrome.exe", None, 600),
    ]
    assert summary.site_processes == {"chrome.exe"}
