from datetime import datetime, timedelta, timezone

import pytest

from app.tracker.intervals import Interval, IntervalTracker

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
CHROME = "chrome.exe"
CODE = "Code.exe"


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def interval(process, activity, start, end):
    return Interval(process, activity, at(start), at(end))


class Clock:
    """Drives a tracker with fake time. Wall clock and monotonic clock start in step."""

    def __init__(self, poll=1, threshold=60):
        self.tracker = IntervalTracker(poll, threshold)

    def sample(self, second, process=CHROME, idle=0, wall=None):
        wall = second if wall is None else wall
        return self.tracker.observe(at(wall), 1000.0 + second, process, idle)

    def run(self, seconds, process=CHROME, last_input=None):
        """Sample every given second. Without last_input the user is always active."""
        closed = []
        for second in seconds:
            idle = 0 if last_input is None else second - last_input
            closed += self.sample(second, process, idle)
        return closed

    def close(self, second, wall=None):
        wall = second if wall is None else wall
        return self.tracker.close(at(wall), 1000.0 + second)


@pytest.fixture
def clock():
    return Clock()


def test_unchanged_state_produces_no_interval(clock):
    assert clock.run(range(0, 100)) == []


def test_application_change_closes_previous_interval(clock):
    clock.run(range(0, 10))
    assert clock.run(range(10, 15), CODE) == [interval(CHROME, "active", 0, 10)]
    assert clock.close(15) == [interval(CODE, "active", 10, 15)]


def test_idle_starts_at_last_input(clock):
    clock.run(range(0, 21))
    # Last input at second 20: still active at 79, idle at exactly 80.
    assert clock.run(range(21, 80), last_input=20) == []
    assert clock.sample(80, idle=60) == [interval(CHROME, "active", 0, 20)]
    assert clock.close(84) == [interval(CHROME, "idle", 20, 84)]


def test_input_ends_idle_and_resumes_active(clock):
    clock.run(range(0, 100), last_input=10)
    assert clock.sample(100, idle=0.2) == [interval(CHROME, "idle", 10, 100)]
    assert clock.close(104) == [interval(CHROME, "active", 100, 104)]


def test_active_interval_after_idle_starts_when_idle_ends(clock):
    clock.run(range(0, 100), last_input=10)
    clock.run(range(100, 110))
    assert clock.close(110) == [interval(CHROME, "active", 100, 110)]


def test_idle_start_is_not_before_open_interval_start(clock):
    clock.run(range(0, 40), last_input=10)
    # The application changes by itself at 40, without input.
    assert clock.run(range(40, 70), CODE, last_input=10) == [interval(CHROME, "active", 0, 40)]
    # Code.exe has no active time left, so only its idle interval exists.
    assert clock.sample(70, CODE, idle=60) == []
    assert clock.close(75) == [interval(CODE, "idle", 40, 75)]


def test_application_change_while_idle_stays_idle(clock):
    clock.run(range(0, 80), last_input=10)
    assert clock.sample(80, CODE, idle=70) == [interval(CHROME, "idle", 10, 80)]
    assert clock.close(85) == [interval(CODE, "idle", 80, 85)]


def test_idle_and_application_change_in_one_sample(clock):
    clock.run(range(0, 70), last_input=10)
    # Chrome was in the foreground until 70, so the idle time before that belongs to Chrome.
    assert clock.sample(70, CODE, idle=60) == [
        interval(CHROME, "active", 0, 10),
        interval(CHROME, "idle", 10, 70),
    ]
    assert clock.close(75) == [interval(CODE, "idle", 70, 75)]


def test_intervals_form_a_chain_without_overlap_or_holes(clock):
    closed = clock.run(range(0, 10))
    closed += clock.run(range(10, 30), CODE)
    closed += clock.run(range(30, 120), CODE, last_input=29)
    closed += clock.run(range(120, 130), CHROME, last_input=29)
    closed += clock.run(range(130, 140), None)
    closed += clock.run(range(1000, 1010), CHROME)  # Gap from 139 to 1000.
    closed += clock.close(1010)

    assert [(item.process_name, item.activity_type) for item in closed] == [
        (CHROME, "active"),
        (CODE, "active"),
        (CODE, "idle"),
        (CHROME, "idle"),
        ("unknown", "active"),
        (None, "passive"),
        (CHROME, "active"),
    ]
    assert closed[0].start_time_utc == at(0)
    assert closed[-1].end_time_utc == at(1010)
    for previous, following in zip(closed, closed[1:]):
        assert previous.end_time_utc == following.start_time_utc
    assert all(item.duration_seconds > 0 for item in closed)

    totals = dict.fromkeys(("active", "idle", "passive"), 0)
    for item in closed:
        totals[item.activity_type] += item.duration_seconds
    assert totals == {"active": 10 + 19 + 9 + 10, "idle": 101, "passive": 861}


def test_gap_is_recorded_as_passive(clock):
    clock.run(range(0, 11))
    closed = clock.sample(3600) + clock.close(3605)
    assert closed == [
        interval(CHROME, "active", 0, 10),
        interval(None, "passive", 10, 3600),
        interval(CHROME, "active", 3600, 3605),
    ]
    assert closed[1].duration_seconds == 3600 - 10


def test_gap_while_idle(clock):
    clock.run(range(0, 100), last_input=10)
    closed = clock.sample(3600, idle=0) + clock.close(3605)
    assert closed == [
        interval(CHROME, "idle", 10, 99),
        interval(None, "passive", 99, 3600),
        interval(CHROME, "active", 3600, 3605),
    ]


def test_idle_continuing_after_gap_does_not_include_the_gap(clock):
    clock.run(range(0, 100), last_input=10)
    closed = clock.sample(3600, idle=3590) + clock.close(3605)
    assert closed == [
        interval(CHROME, "idle", 10, 99),
        interval(None, "passive", 99, 3600),
        interval(CHROME, "idle", 3600, 3605),
    ]


def test_idle_after_gap_is_not_backdated_into_the_gap(clock):
    clock.run(range(0, 11))
    assert clock.sample(3600, idle=3595) == [
        interval(CHROME, "active", 0, 10),
        interval(None, "passive", 10, 3600),
    ]
    assert clock.close(3605) == [interval(CHROME, "idle", 3600, 3605)]


def test_gap_right_after_first_sample(clock):
    clock.sample(0)
    assert clock.sample(100) == [interval(None, "passive", 0, 100)]


def test_wall_clock_set_back_during_gap_keeps_the_chain(clock):
    clock.run(range(0, 11))
    assert clock.sample(100, wall=5) == [interval(CHROME, "active", 0, 10)]
    assert clock.close(101, wall=20) == [interval(CHROME, "active", 10, 20)]


@pytest.mark.parametrize(
    ("poll", "seconds", "is_gap"),
    [(1, 5, False), (1, 5.1, True), (10, 30, False), (10, 30.1, True)],
)
def test_gap_limit(poll, seconds, is_gap):
    clock = Clock(poll=poll)
    clock.sample(0)
    clock.sample(1)
    closed = clock.sample(1 + seconds)
    assert [item.activity_type for item in closed] == (["active", "passive"] if is_gap else [])


def test_missing_process_is_unknown(clock):
    clock.run(range(0, 5))
    assert clock.run(range(5, 8), None) == [interval(CHROME, "active", 0, 5)]
    assert clock.sample(8) == [interval("unknown", "active", 5, 8)]


def test_wall_clock_set_back_does_not_overlap(clock):
    clock.sample(0)
    first = clock.sample(4, CODE, wall=100)
    second = clock.sample(5, CHROME, wall=50)
    third = clock.sample(6, CODE, wall=110)
    assert first == [interval(CHROME, "active", 0, 100)]
    assert second == []  # Zero length: time is held at 100 until the clock catches up.
    assert third == [interval(CHROME, "active", 100, 110)]


def test_close_without_samples(clock):
    assert clock.close(0) == []


def test_close_returns_open_interval_once(clock):
    clock.run(range(0, 5))
    assert clock.close(5) == [interval(CHROME, "active", 0, 5)]
    assert clock.close(6) == []


def test_close_with_zero_length_interval(clock):
    clock.sample(0)
    assert clock.close(0) == []


def test_close_after_gap_adds_passive_interval(clock):
    clock.run(range(0, 11))
    assert clock.close(3600) == [
        interval(CHROME, "active", 0, 10),
        interval(None, "passive", 10, 3600),
    ]


def test_duration():
    assert interval(CHROME, "active", 10, 12.5).duration_seconds == 2.5


def test_open_interval_ends_at_the_last_sample(clock):
    assert clock.tracker.open_interval is None
    clock.run(range(0, 8))
    assert clock.tracker.open_interval == Interval(CHROME, "active", at(0), at(7), "open")
    clock.close(9)
    assert clock.tracker.open_interval is None


def test_open_interval_is_read_only(clock):
    with pytest.raises(AttributeError):
        clock.tracker.open_interval = None


def test_returned_intervals_are_closed(clock):
    clock.run(range(0, 5))
    assert [item.status for item in clock.close(100)] == ["closed", "closed"]
