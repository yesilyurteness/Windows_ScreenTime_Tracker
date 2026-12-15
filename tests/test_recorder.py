from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.database import repository
from app.database.connection import open_database
from app.database.models import system_events, usage_intervals
from app.tracker.intervals import IntervalTracker
from app.tracker.recorder import IntervalRecorder
from app.tracker.system_monitor import SystemEvent

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
CHROME = "chrome.exe"
CODE = "Code.exe"


def at(seconds):
    return T0 + timedelta(seconds=seconds)


class Harness:
    """A real tracker and recorder on a temporary database, driven with fake time."""

    def __init__(self, db):
        self.db = db
        self.tracker = IntervalTracker(1, 60)
        self.recorder = IntervalRecorder(db, checkpoint_interval_seconds=60)

    def sample(self, second, process=CHROME, idle=0, wall=None):
        wall = second if wall is None else wall
        closed = self.tracker.observe(at(wall), 1000.0 + second, process, idle)
        self.recorder.record(closed, self.tracker.open_interval, 1000.0 + second)

    def run(self, seconds, process=CHROME, last_input=None):
        for second in seconds:
            self.sample(second, process, 0 if last_input is None else second - last_input)

    def close(self, second, events=()):
        closed = self.tracker.close(at(second), 1000.0 + second)
        self.recorder.record(closed, None, 1000.0 + second, events)

    def send(self, event_type, second):
        event = SystemEvent(event_type, at(second), 1000.0 + second, "wts")
        closed = getattr(self.tracker, event_type)(event.time_utc, event.monotonic)
        self.recorder.record(closed, self.tracker.open_interval, event.monotonic, [event])

    def events(self):
        with self.db.connect() as connection:
            return [
                (row.event_type, (row.event_time_utc - T0).total_seconds())
                for row in connection.execute(select(system_events))
            ]

    def rows(self):
        """(process, activity, start, end, status), with times in seconds since T0."""
        query = select(usage_intervals).order_by(usage_intervals.c.start_time_utc)
        with self.db.connect() as connection:
            return [
                (
                    row.process_name,
                    row.activity_type,
                    (row.start_time_utc - T0).total_seconds(),
                    (row.end_time_utc - T0).total_seconds(),
                    row.status,
                )
                for row in connection.execute(query)
            ]


@pytest.fixture
def harness(tmp_path):
    db = open_database(tmp_path)
    yield Harness(db)
    db.dispose()


def test_open_interval_is_checkpointed_every_interval(harness):
    harness.sample(0)
    assert harness.rows() == [(CHROME, "active", 0, 0, "open")]
    harness.run(range(1, 60))
    assert harness.rows() == [(CHROME, "active", 0, 0, "open")]
    harness.run(range(60, 120))
    assert harness.rows() == [(CHROME, "active", 0, 60, "open")]
    harness.sample(120)
    assert harness.rows() == [(CHROME, "active", 0, 120, "open")]


def test_checkpoint_timer_restarts_with_a_new_interval(harness):
    harness.run(range(0, 50))
    harness.run(range(50, 110), CODE)
    assert harness.rows()[-1] == (CODE, "active", 50, 50, "open")
    harness.sample(110, CODE)
    assert harness.rows()[-1] == (CODE, "active", 50, 110, "open")


def test_idle_closes_active_before_its_last_checkpoint(harness):
    harness.run(range(0, 80), last_input=20)
    assert harness.rows() == [(CHROME, "active", 0, 60, "open")]
    harness.sample(80, idle=60)
    assert harness.rows() == [
        (CHROME, "active", 0, 20, "closed"),
        (CHROME, "idle", 20, 20, "open"),
    ]


def test_gap_is_written_as_closed_passive(harness):
    harness.run(range(0, 11))
    harness.sample(3600)
    assert harness.rows() == [
        (CHROME, "active", 0, 10, "closed"),
        (None, "passive", 10, 3600, "closed"),
        (CHROME, "active", 3600, 3600, "open"),
    ]


def test_idle_replaces_active_interval_with_the_same_start(harness):
    harness.run(range(0, 40), last_input=10)
    harness.run(range(40, 71), CODE, last_input=10)
    assert harness.rows() == [
        (CHROME, "active", 0, 40, "closed"),
        (CODE, "idle", 40, 40, "open"),
    ]


def test_passive_replaces_first_interval_with_the_same_start(harness):
    harness.sample(0)
    harness.sample(100)
    assert harness.rows() == [
        (None, "passive", 0, 100, "closed"),
        (CHROME, "active", 100, 100, "open"),
    ]


def test_zero_length_interval_after_clock_set_back_is_replaced(harness):
    harness.sample(0)
    harness.sample(4, CODE, wall=100)
    harness.sample(5, CHROME, wall=50)
    assert harness.rows() == [
        (CHROME, "active", 0, 100, "closed"),
        (CHROME, "active", 100, 100, "open"),
    ]


def test_close_without_duration_leaves_no_row(harness):
    harness.sample(0)
    harness.close(0)
    assert harness.rows() == []


def test_failed_write_is_rolled_back_and_retried(harness, monkeypatch):
    harness.run(range(0, 10))

    def fail(*args):
        raise RuntimeError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "open_interval", fail)
        with pytest.raises(RuntimeError):
            harness.sample(10, CODE)
    assert harness.rows() == [(CHROME, "active", 0, 0, "open")]

    harness.close(15)
    assert harness.rows() == [
        (CHROME, "active", 0, 10, "closed"),
        (CODE, "active", 10, 15, "closed"),
    ]


def test_row_taken_over_by_another_tracker_is_an_error(harness):
    harness.run(range(0, 10))
    with harness.db.begin() as connection:
        repository.reconcile_open_intervals(connection)
    with pytest.raises(repository.IntervalNotOpenError):
        harness.sample(10, CODE)
    assert harness.rows() == [(CHROME, "active", 0, 0, "estimated")]


def test_lock_and_unlock_are_written_with_their_intervals(harness):
    harness.run(range(0, 10))
    harness.send("lock", 10)
    assert harness.rows() == [
        (CHROME, "active", 0, 10, "closed"),
        (None, "locked", 10, 10, "open"),
    ]
    harness.run(range(11, 71))
    assert harness.rows()[-1] == (None, "locked", 10, 70, "open")
    harness.send("unlock", 71)
    assert harness.rows()[-1] == (None, "locked", 10, 71, "closed")
    harness.sample(72)
    harness.close(75)
    assert harness.rows()[-1] == (CHROME, "active", 71, 75, "closed")
    assert harness.events() == [("lock", 10), ("unlock", 71)]


def test_sleep_while_locked(harness):
    harness.send("lock", 0)
    harness.send("suspend", 4)
    harness.sample(3600)
    harness.send("resume", 3600.5)
    harness.close(3604)
    assert harness.rows() == [
        (None, "locked", 0, 4, "closed"),
        (None, "passive", 4, 3600, "closed"),
        (None, "locked", 3600, 3604, "closed"),
    ]


def test_event_without_interval_change_keeps_the_open_row(harness):
    harness.run(range(0, 10))
    harness.send("unlock", 10)
    assert harness.rows() == [(CHROME, "active", 0, 0, "open")]
    assert harness.events() == [("unlock", 10)]


def test_interval_and_event_are_one_transaction(harness, monkeypatch):
    harness.run(range(0, 10))

    def fail(*args):
        raise RuntimeError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "add_system_event", fail)
        with pytest.raises(RuntimeError):
            harness.send("lock", 10)
    assert harness.rows() == [(CHROME, "active", 0, 0, "open")]

    harness.close(12)  # Retries both.
    assert harness.rows() == [
        (CHROME, "active", 0, 10, "closed"),
        (None, "locked", 10, 12, "closed"),
    ]
    assert harness.events() == [("lock", 10)]
