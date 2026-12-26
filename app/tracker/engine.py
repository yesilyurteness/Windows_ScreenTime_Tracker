"""Tracking loop: samples Windows and stores intervals in the database."""

import logging
import time
from collections.abc import Callable

from app.analytics.sites import DEFAULT_SITES_PATH, SITES_FILE_NAME, SiteMap, load_sites
from app.database import repository
from app.database.connection import DATABASE_ERRORS, database_error_text, open_database
from app.tracker.audio import is_process_audible
from app.tracker.browser import BrowserSites
from app.tracker.event_log import import_events
from app.tracker.event_scheduler import EventImportScheduler
from app.tracker.icons import IconCollector
from app.tracker.foreground import get_foreground_window
from app.tracker.idle_detector import effective_idle_seconds, get_idle_seconds
from app.tracker.intervals import Interval, IntervalTracker
from app.tracker.recorder import IntervalRecorder
from app.tracker.session_tracker import is_session_locked
from app.tracker.system_monitor import (
    LOCK,
    MONITOR_FAILED,
    RESUME,
    SUSPEND,
    UNLOCK,
    SystemEvent,
    SystemMonitor,
)
from app.utils.config import Config
from app.utils.time_utils import utc_now

PROBE_INTERVAL_SECONDS = 1

logger = logging.getLogger(__name__)


def run_tracker(config: Config, stop_requested: Callable[[], bool] = lambda: False) -> int:
    """Track until Ctrl+C, --stop, the end of the Windows session or an unexpected error.

    Returns the process exit code. stop_requested is asked once per check.

    A failed database write also stops the tracker. Running on without storing anything
    would look like tracking while the data is lost.
    """
    try:
        database = open_database(config.data_dir)
        with database.begin() as connection:
            estimated = repository.reconcile_open_intervals(connection)
    except DATABASE_ERRORS as error:
        logger.error("Cannot open the database: %s", database_error_text(error))
        return 1
    if estimated:
        logger.warning(
            "%d open interval(s) from an unexpected stop marked as estimated", estimated
        )

    try:
        logger.info("%d new event(s) imported from the Windows event log", import_events(database))
    except Exception as error:
        # Only past events are missing, and the next start tries again.
        logger.error("Windows event log not imported: %s", type(error).__name__)

    tracker = IntervalTracker(config.poll_interval_seconds, config.idle_threshold_seconds)
    recorder = IntervalRecorder(database, config.checkpoint_interval_seconds)
    browser = BrowserSites(load_site_map(config.data_dir), config.browsers)
    scheduler = EventImportScheduler(config.data_dir, config.event_import_interval_minutes * 60)
    icons = IconCollector(config.data_dir)
    logger.info("Tracker started, stop it with Ctrl+C or run.py --stop")
    monitor = SystemMonitor()
    monitor.start()
    scheduler.start()
    icons.start()
    last_audible: float | None = None
    stop: SystemEvent | None = None
    events: list[SystemEvent] = []
    exit_code = 0
    # After the monitor has started, because only a later unlock ends the locked interval.
    if is_session_locked():
        tracker.lock(utc_now(), time.monotonic())
    try:
        while True:
            stop = next((event for event in events if event.is_stop), None)
            if stop:
                logger.info("Tracker stopped by Windows: %s", stop.event_type)
                break
            if events:
                # Written before the next sample, because the computer may fall asleep now.
                closed = _apply_events(tracker, events)
                recorder.record(closed, tracker.open_interval, time.monotonic(), _real(events))
            if stop_requested():
                logger.info("Tracker stopped by --stop")
                break

            now_monotonic = time.monotonic()
            process_name, idle_seconds, site = None, 0.0, None
            if not tracker.is_locked:
                hwnd, process_name = get_foreground_window()
                icons.seen(process_name)  # Saved in the background, once per name.
                site = browser.site_of(hwnd, process_name)
                # Checked every time. Skipping checks would miss the moment the sound ends.
                if is_process_audible(process_name):
                    last_audible = now_monotonic
                idle_seconds = effective_idle_seconds(
                    get_idle_seconds(), now_monotonic, last_audible
                )
            closed = tracker.observe(utc_now(), now_monotonic, process_name, idle_seconds, site)
            _log_intervals(closed)
            recorder.record(closed, tracker.open_interval, now_monotonic)
            events = monitor.wait(config.poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Tracker stopped by user")
    except Exception:
        logger.exception("Tracker stopped by an unexpected error")
        exit_code = 1

    try:
        # Also writes what a failed write above left behind.
        if stop:
            # One short transaction, because Windows ends the process after a few seconds.
            closed = _apply_events(tracker, events)
            closed += _log_intervals(tracker.close(stop.time_utc, stop.monotonic))
            recorder.record(closed, None, stop.monotonic, _real(events))
        else:
            now_monotonic = time.monotonic()
            closed = _log_intervals(tracker.close(utc_now(), now_monotonic))
            recorder.record(closed, None, now_monotonic)
    except Exception:
        logger.exception("The last interval(s) could not be saved")
        exit_code = 1
    finally:
        scheduler.stop()
        icons.stop()
        database.dispose()
        monitor.stop()
    return exit_code


def load_site_map(data_dir) -> SiteMap:
    """The default sites and the user's. A file with an error is skipped with a warning."""
    user_file = data_dir / SITES_FILE_NAME
    sites, problems = load_sites(DEFAULT_SITES_PATH, user_file if user_file.exists() else None)
    for problem in problems:
        logger.warning("Site file ignored: %s", problem)
    return sites


def run_probe() -> int:
    """Print raw samples and system events until Ctrl+C, for manual checks.

    Nothing is stored or written to the log.
    """
    monitor = SystemMonitor()
    monitor.start()
    try:
        while True:
            _, process_name = get_foreground_window()
            print(
                f"process_name={process_name} idle_seconds={get_idle_seconds():.1f} "
                f"audible={is_process_audible(process_name)}",
                flush=True,
            )
            events = monitor.wait(PROBE_INTERVAL_SECONDS)
            for event in events:
                print(format_event(event), flush=True)
            if any(event.is_stop for event in events):
                return 0
    except KeyboardInterrupt:
        return 0
    finally:
        monitor.stop()


def _apply_events(tracker: IntervalTracker, events: list[SystemEvent]) -> list[Interval]:
    """Pass events to the tracker and return the intervals they closed."""
    actions = {
        LOCK: tracker.lock,
        UNLOCK: tracker.unlock,
        SUSPEND: tracker.suspend,
        RESUME: tracker.resume,
        # No unlock event can arrive any more, so the tracker must not stay locked.
        MONITOR_FAILED: tracker.unlock,
    }
    closed = []
    for event in events:
        if event.is_stop:
            break
        logger.debug(format_event(event))
        if event.event_type in actions:
            closed += actions[event.event_type](event.time_utc, event.monotonic)
    return _log_intervals(closed)


def _real(events: list[SystemEvent]) -> list[SystemEvent]:
    return [event for event in events if event.event_type != MONITOR_FAILED]


def _log_intervals(intervals: list[Interval]) -> list[Interval]:
    """Debug only: the log file must not become a second copy of the usage history."""
    for interval in intervals:
        logger.debug(format_interval(interval))
    return intervals


def format_event(event: SystemEvent) -> str:
    """One line with the local time of the event."""
    text = (
        f"event | {event.event_type} | {event.source} | "
        f"{event.time_utc.astimezone():%Y-%m-%d %H:%M:%S}"
    )
    return f"{text} | {event.description}" if event.description else text


def format_interval(interval: Interval) -> str:
    """One line with local start and end times. Passive and locked ones have no process.

    The site is not written: the log must not become a browsing history.
    """
    start = interval.start_time_utc.astimezone()
    end = interval.end_time_utc.astimezone()
    return (
        f"{interval.process_name or '-'} | {interval.activity_type} | "
        f"{start:%Y-%m-%d %H:%M:%S} - {end:%H:%M:%S} | {interval.duration_seconds:.1f}s"
    )
