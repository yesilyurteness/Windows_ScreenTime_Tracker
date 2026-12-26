import logging
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import run
from app.analytics.activity import app_switches
from app.database import repository
from app.database.connection import open_database
from app.database.models import system_events
from app.tracker import audio, engine, system_monitor
from app.tracker.browser import BrowserSites
from app.tracker.intervals import Interval
from app.tracker.system_monitor import SystemEvent, SystemMonitor
from app.utils.config import Config

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def config(tmp_path):
    return Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def stored(config):
    """Read all stored intervals as (process, activity, seconds, status)."""

    def _stored():
        db = open_database(config.data_dir)
        with db.connect() as connection:
            found = repository.read_intervals(
                connection, T0 - timedelta(days=1), T0 + timedelta(days=1)
            )
        db.dispose()
        return [(i.process_name, i.activity_type, i.duration_seconds, i.status) for i in found]

    return _stored


@pytest.fixture
def stored_events(config):
    def _stored_events():
        db = open_database(config.data_dir)
        with db.connect() as connection:
            found = connection.execute(select(system_events)).all()
        db.dispose()
        return [
            (row.event_type, row.source, (row.event_time_utc - T0).total_seconds())
            for row in found
        ]

    return _stored_events


@pytest.fixture
def script(monkeypatch, caplog):
    """Play a list of foreground processes, one per second. An exception ends the script.

    idle(second) is the time since the last input. audible(process, second) tells whether
    that process plays sound. events are (second, type, source) and interrupt the wait
    between two samples, as the real monitor does.
    """
    caplog.set_level(logging.DEBUG)

    def _script(
        steps,
        stop=KeyboardInterrupt,
        start=0,
        idle=lambda second: 0.0,
        audible=lambda process, second: False,
        events=(),
    ):
        seconds = start
        steps = iter(steps)
        events = list(events)

        class FakeMonitor:
            def start(self):
                pass

            def stop(self):
                pass

            def wait(self, timeout):
                nonlocal seconds
                if events and events[0][0] <= seconds + timeout:
                    second, event_type, source = events.pop(0)
                    seconds = second
                    time_utc = T0 + timedelta(seconds=second)
                    return [SystemEvent(event_type, time_utc, float(second), source)]
                seconds += timeout
                return []

        titles = {}

        def foreground_window():
            """A step is a process name, or a process name and the window title."""
            try:
                step = next(steps)
            except StopIteration:
                raise stop from None
            process, title = step if isinstance(step, tuple) else (step, "")
            titles[1] = title
            return 1, process

        class FakeScheduler:
            def __init__(self, *args):
                pass

            def start(self):
                pass

            def stop(self):
                pass

        class FakeIcons:
            def __init__(self, data_dir):
                ICONS_SEEN.clear()
                ICONS_SEEN.append(("folder", data_dir))

            def start(self):
                ICONS_SEEN.append("start")

            def stop(self):
                ICONS_SEEN.append("stop")

            def seen(self, process_name):
                ICONS_SEEN.append(process_name)

        def browser_sites(sites, browsers):
            return BrowserSites(
                sites, browsers, is_private=lambda hwnd: False, read_title=titles.get
            )

        monkeypatch.setattr(engine, "get_foreground_window", foreground_window)
        monkeypatch.setattr(engine, "BrowserSites", browser_sites)
        monkeypatch.setattr(engine, "EventImportScheduler", FakeScheduler)
        monkeypatch.setattr(engine, "IconCollector", FakeIcons)
        monkeypatch.setattr(engine, "get_idle_seconds", lambda: idle(seconds))
        monkeypatch.setattr(engine, "is_process_audible", lambda name: audible(name, seconds))
        monkeypatch.setattr(engine, "utc_now", lambda: T0 + timedelta(seconds=seconds))
        monkeypatch.setattr(engine.time, "monotonic", lambda: float(seconds))
        monkeypatch.setattr(engine, "SystemMonitor", FakeMonitor)
        monkeypatch.setattr(engine, "is_session_locked", lambda: False)
        monkeypatch.setattr(engine, "import_events", lambda database: 0)

    return _script


# What the fake icon collector was told, in order.
ICONS_SEEN = []


def interval_lines(caplog):
    return [r.getMessage() for r in caplog.records if " | " in r.getMessage()]


def test_format_interval_uses_local_time():
    start = datetime(2026, 1, 5, 14, 3, 5).astimezone()
    end = datetime(2026, 1, 5, 14, 10, 22).astimezone()
    interval = Interval(
        "chrome.exe", "active", start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    )
    assert engine.format_interval(interval) == (
        "chrome.exe | active | 2026-01-05 14:03:05 - 14:10:22 | 437.0s"
    )


def test_format_interval_without_process():
    interval = Interval(None, "passive", T0, T0 + timedelta(seconds=90))
    assert engine.format_interval(interval).startswith("- | passive | ")


def test_ctrl_c_after_gap_writes_open_and_passive_interval(
    script, caplog, monkeypatch, config, stored
):
    script(["chrome.exe", "chrome.exe"])
    # The last wait takes 100 seconds, as if the computer had slept.
    wait, durations = engine.SystemMonitor.wait, iter([1, 100])
    monkeypatch.setattr(engine.SystemMonitor, "wait", lambda self, _: wait(self, next(durations)))
    assert engine.run_tracker(config) == 0
    chrome, passive = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 1.0s")
    assert passive.startswith("- | passive") and passive.endswith("| 100.0s")
    assert stored() == [
        ("chrome.exe", "active", 1, "closed"),
        (None, "passive", 100, "closed"),
    ]


def test_ctrl_c_writes_open_interval_and_returns_zero(script, caplog, config, stored):
    script(["chrome.exe", "chrome.exe", "Code.exe"])
    assert engine.run_tracker(config) == 0
    chrome, code = interval_lines(caplog)
    assert chrome.startswith("chrome.exe | active") and chrome.endswith("| 2.0s")
    assert code.startswith("Code.exe | active") and code.endswith("| 1.0s")
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert stored() == [
        ("chrome.exe", "active", 2, "closed"),
        ("Code.exe", "active", 1, "closed"),
    ]


def test_unexpected_error_is_logged_with_traceback_and_returns_nonzero(
    script, caplog, config, stored
):
    script(["chrome.exe", "chrome.exe"], stop=RuntimeError("boom"))
    assert engine.run_tracker(config) == 1
    (line,) = interval_lines(caplog)
    assert line.startswith("chrome.exe | active") and line.endswith("| 2.0s")
    (error,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert error.exc_info[0] is RuntimeError
    assert stored() == [("chrome.exe", "active", 2, "closed")]


def test_interval_lines_are_debug_only(script, caplog, config):
    script(["chrome.exe", "Code.exe", "Code.exe"])
    engine.run_tracker(config)
    levels = {r.levelno for r in caplog.records if " | " in r.getMessage()}
    assert levels == {logging.DEBUG}


def test_restart_keeps_previous_records(script, config, stored):
    script(["chrome.exe", "chrome.exe"])
    engine.run_tracker(config)
    script(["Code.exe", "Code.exe"], start=100)
    engine.run_tracker(config)
    assert stored() == [
        ("chrome.exe", "active", 2, "closed"),
        ("Code.exe", "active", 2, "closed"),
    ]


def test_open_row_of_a_crashed_tracker_is_estimated(script, caplog, config, stored):
    crashed = Interval("chrome.exe", "active", T0, T0 + timedelta(seconds=60))
    db = open_database(config.data_dir)
    with db.begin() as connection:
        row_id = repository.open_interval(connection, crashed)
        repository.checkpoint_interval(connection, row_id, crashed)
    db.dispose()

    script(["Code.exe", "Code.exe"], start=100)
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 60, "estimated"),
        ("Code.exe", "active", 2, "closed"),
    ]
    assert "1 open interval(s)" in caplog.text


def test_write_error_stops_the_tracker_and_retries_once(
    script, caplog, config, stored, monkeypatch
):
    script(["chrome.exe", "chrome.exe", "Code.exe", "Code.exe"])
    write, failures = repository.open_interval, iter([False, True])

    def fail_once(*args):
        if next(failures):
            raise RuntimeError("disk full")
        return write(*args)

    monkeypatch.setattr(repository, "open_interval", fail_once)
    assert engine.run_tracker(config) == 1
    assert "disk full" in caplog.text
    # Code.exe was seen in one sample only, so its interval has no duration.
    assert stored() == [("chrome.exe", "active", 2, "closed")]


def test_failed_final_write_returns_nonzero_after_ctrl_c(
    script, caplog, config, stored, monkeypatch
):
    script(["chrome.exe", "chrome.exe"])

    def fail(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repository, "close_interval", fail)
    assert engine.run_tracker(config) == 1
    assert "could not be saved" in caplog.text
    assert stored() == [("chrome.exe", "active", 0, "open")]


def test_unusable_data_folder_is_logged_without_its_path(script, caplog, config):
    config.data_dir.write_text("a file, not a folder")
    script([])
    assert engine.run_tracker(config) == 1
    assert "Cannot open the database" in caplog.text
    assert config.data_dir.parent.name not in caplog.text


def test_playback_without_input_stays_active(script, config, stored):
    script(["chrome.exe"] * 200, idle=float, audible=lambda process, second: True)
    engine.run_tracker(config)
    assert stored() == [("chrome.exe", "active", 200, "closed")]


def test_idle_starts_when_the_sound_ended(script, config, stored):
    # The last input was at second 0 and the video ended at second 100.
    script(["chrome.exe"] * 170, idle=float, audible=lambda process, second: second <= 100)
    engine.run_tracker(config)
    assert stored() == [
        ("chrome.exe", "active", 100, "closed"),
        ("chrome.exe", "idle", 70, "closed"),
    ]


def test_background_sound_does_not_prevent_idle(script, config, stored):
    script(
        ["Code.exe"] * 90,
        idle=lambda second: max(0.0, second - 10),
        audible=lambda process, second: process == "Spotify.exe",
    )
    engine.run_tracker(config)
    assert stored() == [
        ("Code.exe", "active", 10, "closed"),
        ("Code.exe", "idle", 80, "closed"),
    ]


def test_audio_error_does_not_stop_the_tracker(script, config, stored, monkeypatch):
    def fail():
        raise OSError("no audio service")

    script(["chrome.exe"] * 90, idle=lambda second: max(0.0, second - 10))
    monkeypatch.setattr(engine, "is_process_audible", audio.is_process_audible)
    monkeypatch.setattr(audio.AudioUtilities, "GetDeviceEnumerator", fail)
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 10, "closed"),
        ("chrome.exe", "idle", 80, "closed"),
    ]


def test_lock_and_unlock(script, config, stored, stored_events):
    # Nothing is read from Windows while locked, so the script has no steps for that time.
    script(
        ["chrome.exe"] * 10 + ["Code.exe"] * 5,
        events=[(9.5, "lock", "wts"), (100.5, "unlock", "wts")],
        audible=lambda process, second: not 9.5 <= second < 100.5 or pytest.fail("read"),
    )
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 9.5, "closed"),
        (None, "locked", 91, "closed"),
        ("Code.exe", "active", 5, "closed"),
    ]
    assert stored_events() == [("lock", "wts", 9.5), ("unlock", "wts", 100.5)]


@pytest.mark.parametrize("source", ["endsession", "console"])
def test_shutdown_closes_the_open_interval_and_returns_zero(
    script, caplog, config, stored, stored_events, source
):
    script(["chrome.exe"] * 10, events=[(5.5, "shutdown", source)])
    assert engine.run_tracker(config) == 0
    assert stored() == [("chrome.exe", "active", 5.5, "closed")]
    assert stored_events() == [("shutdown", source, 5.5)]
    assert "shutdown" in caplog.text


def test_shutdown_is_one_transaction(script, config, stored, stored_events, monkeypatch):
    script(["chrome.exe"] * 10, events=[(5.5, "shutdown", "endsession")])

    def fail(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repository, "close_interval", fail)
    assert engine.run_tracker(config) == 1
    assert stored() == [("chrome.exe", "active", 0, "open")]
    assert stored_events() == []


def test_shutdown_while_locked(script, config, stored):
    script(["chrome.exe"] * 10, events=[(5, "lock", "wts"), (8, "logoff", "endsession")])
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 5, "closed"),
        (None, "locked", 3, "closed"),
    ]


def test_tracking_continues_after_the_monitor_failed(script, config, stored, stored_events):
    # Without this the tracker would stay locked forever, because no unlock can arrive.
    script(
        ["chrome.exe"] * 10,
        events=[(5, "lock", "wts"), (8, "monitor_failed", "internal")],
    )
    assert engine.run_tracker(config) == 0
    assert stored() == [
        ("chrome.exe", "active", 5, "closed"),
        (None, "locked", 3, "closed"),
        ("chrome.exe", "active", 5, "closed"),
    ]
    assert stored_events() == [("lock", "wts", 5)]


def test_real_monitor_that_cannot_start_does_not_stop_the_tracker(
    script, caplog, config, stored, monkeypatch
):
    def fail(*args):
        raise OSError("no window")

    script(["chrome.exe"] * 3)
    fake_wait = engine.SystemMonitor.wait

    class BrokenMonitor(SystemMonitor):
        def wait(self, timeout):
            return super().wait(0.01) + fake_wait(self, timeout)

    monkeypatch.setattr(system_monitor.win32gui, "RegisterClass", fail)
    monkeypatch.setattr(engine, "SystemMonitor", BrokenMonitor)
    assert engine.run_tracker(config) == 0
    assert "no longer available" in caplog.text
    assert stored() == [("chrome.exe", "active", 3, "closed")]


def test_start_in_a_locked_session(script, config, stored, stored_events, monkeypatch):
    script(["Code.exe"] * 5, events=[(30.5, "unlock", "wts")])
    monkeypatch.setattr(engine, "is_session_locked", lambda: True)
    assert engine.run_tracker(config) == 0
    assert stored() == [
        (None, "locked", 30.5, "closed"),
        ("Code.exe", "active", 5, "closed"),
    ]
    assert stored_events() == [("unlock", "wts", 30.5)]


def test_unknown_lock_state_at_the_start_changes_nothing(script, config, stored, monkeypatch):
    script(["LockApp.exe"] * 5)
    monkeypatch.setattr(engine, "is_session_locked", lambda: None)
    assert engine.run_tracker(config) == 0
    assert stored() == [("LockApp.exe", "active", 5, "closed")]


def test_events_are_imported_at_the_start(script, config, stored_events, monkeypatch, caplog):
    def import_one(database):
        with database.begin() as connection:
            return int(repository.add_system_event(connection, "logon", T0, "eventlog"))

    script(["chrome.exe"] * 3)
    monkeypatch.setattr(engine, "import_events", import_one)
    assert engine.run_tracker(config) == 0
    assert stored_events() == [("logon", "eventlog", 0)]
    assert "1 new event(s) imported" in caplog.text


def test_failed_import_does_not_stop_the_tracker(script, config, stored, monkeypatch, caplog):
    def fail(database):
        raise OSError("secret path")

    script(["chrome.exe"] * 3)
    monkeypatch.setattr(engine, "import_events", fail)
    assert engine.run_tracker(config) == 0
    assert stored() == [("chrome.exe", "active", 3, "closed")]
    assert "not imported: OSError" in caplog.text and "secret" not in caplog.text


def test_events_are_debug_only(script, caplog, config):
    script(["chrome.exe"] * 10, events=[(5, "lock", "wts"), (6, "unlock", "wts")])
    engine.run_tracker(config)
    records = [r for r in caplog.records if r.getMessage().startswith("event | ")]
    assert [r.levelno for r in records] == [logging.DEBUG] * 2
    assert records[0].getMessage().startswith("event | lock | wts | 2026-01-05 ")


def test_probe_prints_events_and_ends_at_shutdown(script, capsys, config):
    script(["chrome.exe"] * 10, events=[(0.5, "lock", "wts"), (1, "shutdown", "endsession")])
    assert engine.run_probe() == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(" | ")[:3] for line in lines if line.startswith("event")] == [
        ["event", "lock", "wts"],
        ["event", "shutdown", "endsession"],
    ]
    assert not config.data_dir.exists()


def test_probe_prints_raw_samples_until_ctrl_c(script, capsys, caplog):
    script(["chrome.exe", None], audible=lambda process, second: process == "chrome.exe")
    assert engine.run_probe() == 0
    assert capsys.readouterr().out.splitlines() == [
        "process_name=chrome.exe idle_seconds=0.0 audible=True",
        "process_name=None idle_seconds=0.0 audible=False",
    ]
    assert caplog.records == []


@pytest.mark.parametrize("exit_code", [0, 1])
def test_main_returns_tracker_exit_code(monkeypatch, exit_code):
    monkeypatch.setattr(run, "setup_logging", lambda log_dir, verbose: None)
    monkeypatch.setattr(run, "run_tracker", lambda config, stop: exit_code)
    assert run.main([]) == exit_code


def test_main_probe_does_not_start_tracker(monkeypatch):
    monkeypatch.setattr(run, "run_probe", lambda: 0)
    monkeypatch.setattr(run, "run_tracker", lambda config: pytest.fail("tracker started"))
    assert run.main(["--probe"]) == 0


def test_main_passes_verbose_to_logging(monkeypatch):
    seen = []
    monkeypatch.setattr(run, "setup_logging", lambda log_dir, verbose: seen.append(verbose))
    monkeypatch.setattr(run, "run_tracker", lambda config, stop: 0)
    run.main([])
    run.main(["--verbose"])
    assert seen == [False, True]


def test_stop_signal_closes_the_open_interval_and_returns_zero(
    script, config, stored, caplog
):
    script(["chrome.exe"] * 10)
    answers = iter([False, False, False, True])
    assert engine.run_tracker(config, lambda: next(answers)) == 0
    assert stored() == [("chrome.exe", "active", 3.0, "closed")]
    assert "Tracker stopped by --stop" in caplog.text


def test_lock_that_arrives_with_the_stop_signal_is_kept(script, config, stored_events):
    script(["chrome.exe"] * 10, events=[(1.5, "lock", "wts")])
    answers = iter([False, False, True])
    assert engine.run_tracker(config, lambda: next(answers)) == 0
    assert [event[0] for event in stored_events()] == ["lock"]


# Sites in browsers

SECRET = "Letter to my doctor"


def test_site_change_splits_and_the_title_is_never_stored(script, config, caplog, capsys):
    script(
        [
            ("chrome.exe", f"{SECRET} - YouTube - Google Chrome"),
            ("chrome.exe", f"{SECRET} - YouTube - Google Chrome"),
            ("chrome.exe", f"{SECRET} / X - Google Chrome"),
            ("chrome.exe", f"{SECRET} - Google Chrome"),
            ("Code.exe", f"{SECRET} - Visual Studio Code"),
        ]
    )
    assert engine.run_tracker(config) == 0
    db = open_database(config.data_dir)
    with db.connect() as connection:
        found = repository.read_intervals(
            connection, T0 - timedelta(days=1), T0 + timedelta(days=1)
        )
        dump = "\n".join(connection.connection.driver_connection.iterdump())
    db.dispose()
    assert [(i.process_name, i.site, i.duration_seconds) for i in found] == [
        ("chrome.exe", "YouTube", 2),
        ("chrome.exe", "X", 1),
        ("chrome.exe", None, 1),
        ("Code.exe", None, 1),
    ]
    assert SECRET not in dump
    assert SECRET not in caplog.text and "YouTube" not in caplog.text
    assert SECRET not in capsys.readouterr().out
    assert app_switches(found, T0 - timedelta(days=1), T0 + timedelta(days=1)) == 1


def test_sites_are_not_stored_for_other_processes(script, config):
    script([("Code.exe", "Home / X - Google Chrome"), ("Code.exe", "Home / X - Google Chrome")])
    assert engine.run_tracker(config) == 0
    db = open_database(config.data_dir)
    with db.connect() as connection:
        (found,) = repository.read_intervals(
            connection, T0 - timedelta(days=1), T0 + timedelta(days=1)
        )
    db.dispose()
    assert found.site is None


def test_user_site_file_is_used_and_a_broken_one_is_skipped(config, caplog):
    config.data_dir.mkdir(parents=True)
    (config.data_dir / "sites.yaml").write_text(
        "sites:\n  Wiki:\n    category: Other\n    titles: ['- Wikipedia']\n", encoding="utf-8"
    )
    assert engine.load_site_map(config.data_dir).site_of("A - Wikipedia - Google Chrome") == "Wiki"
    (config.data_dir / "sites.yaml").write_text("sites: [", encoding="utf-8")
    sites = engine.load_site_map(config.data_dir)
    assert sites.site_of("Home / X - Google Chrome") == "X"
    assert "Site file ignored: sites.yaml: not yaml in line" in caplog.text


def test_scheduler_runs_with_the_tracker(script, config, monkeypatch):
    script(["chrome.exe"])
    calls = []

    class Scheduler:
        def __init__(self, data_dir, interval_seconds):
            calls.append(("new", data_dir, interval_seconds))

        def start(self):
            calls.append("start")

        def stop(self):
            calls.append("stop")

    monkeypatch.setattr(engine, "EventImportScheduler", Scheduler)
    assert engine.run_tracker(config) == 0
    assert calls == [("new", config.data_dir, 15 * 60), "start", "stop"]


def test_every_foreground_name_goes_to_the_icon_collector(script, config, stored):
    """The collector itself keeps only the first of each name and works in the background."""
    script(["chrome.exe", "Code.exe", "chrome.exe"])
    engine.run_tracker(config)
    assert ICONS_SEEN == [
        ("folder", config.data_dir),
        "start",
        "chrome.exe",
        "Code.exe",
        "chrome.exe",
        "stop",
    ]
