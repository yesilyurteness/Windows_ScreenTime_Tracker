import logging
import threading
from datetime import datetime, timedelta, timezone

from app.tracker.event_scheduler import OVERLAP, EventImportScheduler

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def test_each_import_reads_from_shortly_before_the_last_one(tmp_path):
    clock, calls, opened = Clock(), [], []

    def importer(engine, since):
        calls.append((engine, since))
        return 2

    def opener(path):
        opened.append(path)
        return "engine"

    scheduler = EventImportScheduler(tmp_path, 900, importer, opener, clock)
    clock.now = T0 + timedelta(minutes=15)
    assert scheduler.run_once()
    clock.now = T0 + timedelta(minutes=30)
    assert scheduler.run_once()
    assert calls == [
        ("engine", T0 - OVERLAP),
        ("engine", T0 + timedelta(minutes=15) - OVERLAP),
    ]
    assert opened == [tmp_path]  # One engine for all imports.


def test_failed_import_is_logged_and_retried_from_the_same_time(tmp_path, caplog):
    clock, calls = Clock(), []
    results = iter([OSError("C:\\Users\\someone"), 1])

    def importer(engine, since):
        calls.append(since)
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return result

    scheduler = EventImportScheduler(tmp_path, 900, importer, lambda path: "engine", clock)
    clock.now = T0 + timedelta(minutes=15)
    assert not scheduler.run_once()
    clock.now = T0 + timedelta(minutes=30)
    assert scheduler.run_once()
    assert calls == [T0 - OVERLAP, T0 - OVERLAP]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in errors] == ["Periodic event import failed: OSError"]
    assert "someone" not in caplog.text


def test_failed_database_open_does_not_raise(tmp_path):
    def opener(path):
        raise OSError("disk")

    scheduler = EventImportScheduler(tmp_path, 900, lambda e, s: 0, opener)
    assert not scheduler.run_once()


def test_duration_is_logged(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    scheduler = EventImportScheduler(tmp_path, 900, lambda e, s: 3, lambda path: "engine")
    scheduler.run_once()
    (record,) = caplog.records
    assert record.levelno == logging.INFO
    assert record.getMessage().startswith("3 new event(s) imported from the event log in ")


def test_thread_imports_at_the_interval_until_stopped(tmp_path):
    done = threading.Event()
    calls = []

    def importer(engine, since):
        calls.append(since)
        if len(calls) == 3:
            done.set()
        if len(calls) == 2:
            raise OSError("one failure does not end the thread")
        return 0

    class Engine:
        disposed = False

        def dispose(self):
            Engine.disposed = True

    scheduler = EventImportScheduler(tmp_path, 0.01, importer, lambda path: Engine())
    scheduler.start()
    assert done.wait(5)
    scheduler.stop()
    count = len(calls)
    assert count >= 3
    assert Engine.disposed
    assert not scheduler._thread.is_alive()
    assert len(calls) == count


def test_stop_before_the_first_interval_imports_nothing(tmp_path):
    scheduler = EventImportScheduler(
        tmp_path, 3600, lambda e, s: pytest_fail(), lambda path: pytest_fail()
    )
    scheduler.start()
    scheduler.stop()
    assert not scheduler._thread.is_alive()


def pytest_fail():
    raise AssertionError("imported")
