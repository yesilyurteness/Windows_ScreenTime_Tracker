from datetime import date, datetime, timezone

import pytest

from app.analytics.reports import format_sessions
from app.analytics.sessions import (
    CurrentStatus,
    build_history,
    current_status,
    off_periods,
    report_day,
)
from app.tracker.intervals import Interval
from app.tracker.system_monitor import StoredEvent

DAY = date(2026, 1, 5)
A_WEEK_LATER = datetime(2026, 1, 12, 12, 0).astimezone()


def at(text, day=5):
    """Local time on a day of January 2026, such as "09:30" or "09:30:15"."""
    return datetime.fromisoformat(f"2026-01-{day:02} {text}").astimezone(timezone.utc)


def log(event_type, time, detail=None, day=5):
    description = f"Provider 1: {detail}" if detail else "Provider 1"
    return StoredEvent(event_type, at(time, day), "eventlog", description)


def live(event_type, time, source="wts", day=5):
    return StoredEvent(event_type, at(time, day), source, None)


def tracked(start, end, activity="active", status="closed"):
    process = "a.exe" if activity == "active" else None
    return Interval(process, activity, at(start), at(end), status)


def report(events, intervals=(), day=DAY, now=A_WEEK_LATER):
    return report_day(day, build_history(events, list(intervals), now))


def spans(items):
    """(start, end, reason) with day and local time. None is an unknown time."""

    def text(time):
        return f"{time.astimezone():%d %H:%M}" if time else None

    return [(text(span.start), text(span.end), span.end_reason) for span in items]


BOOT = [log("os_start", "08:00", "full boot"), log("logon", "08:01")]
POWER_OFF = [
    log("logoff", "17:00"),
    log("shutdown_request", "17:00:05", "power off"),
    log("os_stop", "17:00:10"),
]


def test_normal_day():
    events = [
        *BOOT,
        live("lock", "10:00"),
        live("unlock", "10:10"),
        log("suspend", "12:00", "sleep"),
        log("resume", "12:30"),
        *POWER_OFF,
    ]
    intervals = [
        tracked("08:01", "10:00"),
        tracked("10:00", "10:10", "locked"),
        tracked("10:10", "12:00"),
        tracked("12:00", "12:30", "passive"),
        tracked("12:30", "17:00"),
    ]
    day = report(events, intervals)
    assert spans(day.os_runs) == [("05 08:00", "05 17:00", "power off")]
    assert day.os_runs[0].start_detail == "full boot"
    assert spans(day.sessions) == [("05 08:01", "05 17:00", "logoff")]
    assert (day.sleep_count, day.sleep_seconds) == (1, 1800)
    assert (day.lock_count, day.locked_seconds) == (1, 600)
    assert day.covered_seconds == day.session_seconds == (8 * 60 + 59) * 60
    assert not day.session_uncertain and not day.sleep_uncertain
    assert day.stops == []


def test_order_of_the_events_does_not_matter():
    """Windows writes some shutdown events only after the next start."""
    events = [*BOOT, *POWER_OFF]
    assert report(events[::-1]) == report(events)


def test_restart_gives_two_runs():
    events = [
        *BOOT,
        log("logoff", "09:00"),
        log("shutdown_request", "09:00:10", "restart"),
        log("os_stop", "09:00:20"),
        log("os_start", "09:01", "full boot"),
        log("logon", "09:02"),
    ]
    day = report(events, now=at("10:00"))
    assert spans(day.os_runs) == [
        ("05 08:00", "05 09:00", "restart"),
        ("05 09:01", "05 10:00", None),
    ]
    assert spans(day.sessions) == [
        ("05 08:01", "05 09:00", "logoff"),
        ("05 09:02", "05 10:00", None),
    ]
    assert "09:01 - now    full boot, still running" in format_sessions(day)


def test_fast_startup_is_a_power_off_and_not_a_sleep():
    events = [
        *BOOT,
        log("logoff", "17:00"),
        log("os_stop", "17:00:02", "power off (fast startup)"),
        log("os_start", "20:00", "fast startup"),
    ]
    day = report(events, now=at("21:00"))
    assert spans(day.os_runs)[0] == ("05 08:00", "05 17:00", "power off (fast startup)")
    assert day.os_runs[1].start_detail == "fast startup"
    assert day.sleep_count == 0


def test_old_request_does_not_explain_a_shutdown():
    day = report([*BOOT, log("shutdown_request", "09:00", "restart"), log("os_stop", "17:00")])
    assert day.os_runs[0].end_reason == "shutdown or restart"


def test_unexpected_stop_has_no_exact_end():
    events = [
        *BOOT,
        log("resume", "11:00"),
        log("os_start", "15:00", "full boot"),
        log("unexpected_stop", "15:00:05"),
        log("unexpected_stop", "15:00:20"),
        log("logon", "15:01"),
    ]
    intervals = [tracked("08:30", "11:20", status="estimated")]
    day = report(events, intervals, now=at("15:01"))
    assert spans(day.os_runs)[0] == ("05 08:00", None, "unexpected")
    assert spans(day.sessions)[0] == ("05 08:01", None, "unexpected")
    assert day.os_runs[0].last_known == at("11:20")
    assert day.session_uncertain
    assert day.session_seconds == (3 * 60 + 19) * 60
    (stop,) = day.stops
    assert (stop.recorded_as, stop.reason) == ("estimated", "unexpected")
    text = format_sessions(day)
    assert "unexpected shutdown, last sign of activity 11:20" in text
    assert "at least 2 h 50 min signed in since the first record" in text


def test_missing_stop_event_is_an_unknown_end():
    events = [*BOOT, log("os_start", "15:00", "full boot")]
    day = report(events, now=at("16:00"))
    assert spans(day.os_runs)[0] == ("05 08:00", None, "unknown")
    assert spans(day.sessions) == [("05 08:01", None, "unknown")]
    assert "08:00 - ?      full boot, unknown end" in format_sessions(day)


def test_log_that_begins_during_a_session():
    day = report(POWER_OFF)
    assert spans(day.os_runs) == [(None, "05 17:00", "power off")]
    assert spans(day.sessions) == [(None, "05 17:00", "logoff")]
    assert day.session_uncertain


def test_session_over_midnight_is_split_between_the_days():
    events = [
        log("os_start", "22:00", "full boot"),
        log("logon", "22:00:01"),
        log("logoff", "01:00:01", day=6),
        log("os_stop", "01:00:10", day=6),
    ]
    intervals = [Interval("a.exe", "active", at("23:30"), at("00:30", 6))]
    first = report(events, intervals)
    second = report(events, intervals, date(2026, 1, 6))
    assert spans(first.sessions) == spans(second.sessions)
    assert spans(first.sessions) == [("05 22:00", "06 01:00", "logoff")]
    assert (first.session_seconds, second.session_seconds) == (7199, 3601)
    assert (first.covered_seconds, second.covered_seconds) == (1800, 1800)
    assert "2026-01-05 22:00 - 01:00" in format_sessions(second)


def test_running_session_counts_to_the_end_of_the_day():
    day = report(BOOT, now=at("12:00", 8))
    assert day.session_seconds == (15 * 60 + 59) * 60


def test_day_without_events():
    text = format_sessions(report([*BOOT, *POWER_OFF], day=date(2026, 1, 8)))
    assert "No computer start or stop recorded." in text
    assert "No sign-in recorded." in text
    # Missing data must not look like a measured zero.
    assert "Nothing is known about this day" in text
    assert "0 time(s)" not in text


def test_locks_are_shown_even_without_the_event_log():
    text = format_sessions(report([live("lock", "10:00")], [tracked("10:00", "10:10", "locked")]))
    assert "1 time(s), 10 min" in text
    assert "Nothing is known" not in text


def test_start_without_a_sign_in():
    day = report([BOOT[0], log("os_stop", "08:05")])
    assert len(day.os_runs) == 1 and day.sessions == []


def test_coverage_is_the_part_of_the_session_with_a_tracker():
    day = report([*BOOT, *POWER_OFF], [tracked("07:00", "07:30"), tracked("09:01", "10:01")])
    assert day.covered_seconds == 3600
    assert "1 h 0 min of 8 h 59 min signed in (11%)" in format_sessions(day)


def test_one_sleep_reported_by_two_sources_counts_once():
    events = [
        *BOOT,
        live("suspend", "12:00:00", "power"),
        log("suspend", "12:00:01", "sleep"),
        live("resume", "12:30:00", "power"),
        log("resume", "12:30:00.500"),
    ]
    day = report(events)
    assert (day.sleep_count, day.sleep_seconds) == (1, 1800)


def test_sleep_that_turns_into_hibernation_counts_once():
    events = [
        *BOOT,
        log("suspend", "12:00", "sleep"),
        log("suspend", "13:00", "hibernate"),
        log("resume", "14:00"),
    ]
    day = report(events)
    assert (day.sleep_count, day.sleep_seconds) == (1, 7200)


def test_sleep_without_a_wake_up_has_an_unknown_duration():
    events = [*BOOT, log("suspend", "12:00", "sleep"), log("os_start", "15:00", "full boot")]
    day = report(events)
    assert (day.sleep_count, day.sleep_seconds, day.sleep_uncertain) == (1, 0, True)


CLOSE = live("close_request", "09:00:00", "console")


@pytest.mark.parametrize(
    ("events", "reason"),
    [
        ([log("shutdown_request", "09:00:05", "restart")], "restart"),  # User32 1074
        ([log("shutdown_request", "08:59:55", "restart")], "restart"),
        (  # As measured: sign-out after 9 s, Kernel-Power 109 after 16 s.
            [log("logoff", "09:00:09"), log("shutdown_request", "09:00:16", "restart")],
            "restart",
        ),
        ([log("os_stop", "09:00:05", "power off (fast startup)")], "power off (fast startup)"),
        ([log("os_stop", "09:00:05")], "shutdown or restart"),
        ([log("logoff", "09:00:07")], "logoff"),
        ([log("shutdown_request", "09:01:01", "restart")], "unknown"),
        ([log("shutdown_request", "08:59:49", "restart")], "unknown"),
        (  # The restart belongs to the next session.
            [
                log("logoff", "09:00:05"),
                log("logon", "09:00:20"),
                log("shutdown_request", "09:00:50", "restart"),
            ],
            "logoff",
        ),
        ([], "unknown"),
    ],
)
def test_close_request_gets_the_reason_from_the_event_log(events, reason):
    (stop,) = report([*BOOT, CLOSE, *events]).stops
    assert (stop.recorded_as, stop.reason) == ("close_request", reason)


def test_stop_line_shows_the_reason_and_the_recorded_type():
    events = [*BOOT, CLOSE, log("shutdown_request", "09:00:05", "restart")]
    assert "09:00  restart (recorded as close_request)" in format_sessions(report(events))


def test_logoff_and_shutdown_keep_their_own_meaning():
    events = [
        *BOOT,
        live("logoff", "09:00", "endsession"),
        live("shutdown", "10:00", "endsession"),
    ]
    assert [stop.reason for stop in report(events).stops] == ["logoff", "shutdown or restart"]


def test_estimated_interval_before_a_shutdown():
    day = report([*BOOT, *POWER_OFF], [tracked("16:00", "16:59", status="estimated")])
    assert day.stops[0].reason == "power off"


@pytest.mark.parametrize("later", [[], [tracked("16:30", "16:40")]])
def test_estimated_interval_of_a_tracker_that_was_ended(later):
    day = report([*BOOT, *POWER_OFF], [tracked("15:00", "16:00", status="estimated"), *later])
    assert day.stops[0].reason == "unknown"


def test_running_tracker_is_not_a_stop():
    day = report(BOOT, [tracked("09:00", "09:30", status="open")], now=at("09:31"))
    assert day.stops == []


def test_off_periods_need_a_known_stop():
    events = [
        *BOOT,
        *POWER_OFF,
        log("os_start", "07:00", day=6),
        log("os_start", "09:00", day=6),  # The run before it has no stop.
        log("unexpected_stop", "09:00:05", day=6),
    ]
    history = build_history(events, [], A_WEEK_LATER)
    assert off_periods(history) == [(at("17:00:10"), at("07:00", 6))]


@pytest.mark.parametrize(
    ("first", "trackable", "text"),
    [
        (at("12:00", 4), 9 * 3600 - 60, "8 h 59 min signed in (33%)"),
        (at("14:00"), 3 * 3600, "3 h 0 min signed in since the first record (100%)"),
        (at("09:00", 6), 0, "0 min, the first record is later"),
    ],
)
def test_time_before_the_first_record_is_not_expected_to_be_tracked(first, trackable, text):
    used = [tracked("14:00", "17:00")] if trackable else []
    day = report_day(DAY, build_history([*BOOT, *POWER_OFF], used, A_WEEK_LATER, first))
    assert day.session_seconds == 9 * 3600 - 60
    assert day.trackable_seconds == trackable
    assert text in format_sessions(day)


def test_without_any_record_nothing_could_be_tracked():
    day = report([*BOOT, *POWER_OFF])
    assert (day.trackable_seconds, day.covered_seconds) == (0, 0)
    assert not day.trackable_uncertain


def test_unknown_start_before_the_first_record_is_not_uncertain():
    events = [log("os_stop", "17:00"), log("logoff", "16:59"), log("resume", "08:00")]
    intervals = [tracked("12:00", "16:59")]
    day = report(events, intervals)
    assert day.session_uncertain
    assert day.trackable_seconds == day.covered_seconds


def test_sleeps_and_empty_days():
    history = build_history(
        [*BOOT, log("suspend", "12:00"), log("resume", "12:30"), *POWER_OFF], [], A_WEEK_LATER
    )
    (sleep,) = report_day(DAY, history).sleeps
    assert (sleep.start, sleep.end) == (at("12:00"), at("12:30"))
    assert not report_day(DAY, history).is_empty
    assert report_day(date(2026, 1, 6), history).is_empty


def test_span_duration():
    day = report([*BOOT, *POWER_OFF])
    assert day.sessions[0].seconds == 9 * 3600 - 60
    assert not day.sessions[0].is_uncertain
    assert report(POWER_OFF).sessions[0].is_uncertain


def test_start_of_the_tracker_on_a_locked_screen_is_a_lock():
    intervals = [tracked("08:02", "08:02:30", "locked"), tracked("08:02:30", "09:00")]
    day = report([*BOOT, live("unlock", "08:02:30")], intervals, now=at("09:00"))
    assert (day.lock_count, day.locked_seconds) == (1, 30)
    assert "Locked           1 time(s), <1 min" in format_sessions(day)


def test_one_lock_is_counted_once():
    """Sleep divides the locked interval, and so does a restart of the tracker."""
    intervals = [
        tracked("08:02", "09:00", "locked"),
        tracked("09:00", "10:00", "passive"),
        tracked("10:00", "10:30", "locked"),
        tracked("10:30", "11:00"),
        tracked("11:00", "11:10", "locked"),
        tracked("11:20", "11:30", "locked"),
    ]
    events = [*BOOT, live("unlock", "10:30"), live("lock", "11:00"), live("unlock", "11:30")]
    assert report(events, intervals, now=at("12:00")).lock_count == 2


def test_lock_of_an_earlier_session_does_not_hide_a_new_one():
    events = [*BOOT, live("lock", "16:00"), *POWER_OFF, log("os_start", "18:00")]
    intervals = [tracked("16:00", "16:59", "locked"), tracked("18:01", "18:05", "locked")]
    assert report(events, intervals, now=at("19:00")).lock_count == 2


# What is known about now


def status(events, intervals=(), now=A_WEEK_LATER):
    return current_status(build_history(events, list(intervals), now))


def test_current_session():
    found = status([log("os_start", "08:00", "fast startup"), log("logon", "08:01")])
    assert found == CurrentStatus(session_start=at("08:01"))


def test_ended_session_is_not_current():
    found = status(
        [
            log("os_start", "08:00", "full boot"),
            log("logon", "08:01"),
            log("logoff", "09:00"),
            log("os_stop", "09:01"),
        ]
    )
    assert found == CurrentStatus()


def test_unknown_start_is_none():
    assert status([]) == CurrentStatus()


def test_locked_while_the_newest_interval_is_an_open_locked_one():
    events = [log("os_start", "08:00", "full boot"), log("logon", "08:01")]
    open_lock = tracked("09:00", "09:10", "locked", "open")
    assert status(events, [tracked("08:02", "09:00"), open_lock]).session_locked
    closed_lock = tracked("09:00", "09:10", "locked")
    assert not status(events, [closed_lock]).session_locked
    assert not status(events, [tracked("09:00", "09:10", status="open")]).session_locked
