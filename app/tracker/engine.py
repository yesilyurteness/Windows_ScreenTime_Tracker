"""Tracking loop: samples Windows and stores intervals in the database."""

import logging
import time

from app.database import repository
from app.database.connection import DATABASE_ERRORS, database_error_text, open_database
from app.tracker.audio import is_process_audible
from app.tracker.foreground import get_foreground_process_name
from app.tracker.idle_detector import effective_idle_seconds, get_idle_seconds
from app.tracker.intervals import Interval, IntervalTracker
from app.tracker.recorder import IntervalRecorder
from app.utils.config import Config
from app.utils.time_utils import utc_now

PROBE_INTERVAL_SECONDS = 1

logger = logging.getLogger(__name__)


def run_tracker(config: Config) -> int:
    """Track until Ctrl+C or an unexpected error. Returns the process exit code.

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

    tracker = IntervalTracker(config.poll_interval_seconds, config.idle_threshold_seconds)
    recorder = IntervalRecorder(database, config.checkpoint_interval_seconds)
    logger.info("Tracker started, press Ctrl+C to stop")
    last_audible: float | None = None
    exit_code = 0
    try:
        while True:
            now_monotonic = time.monotonic()
            process_name = get_foreground_process_name()
            # Checked every time. Skipping checks would miss the moment the sound ends.
            if is_process_audible(process_name):
                last_audible = now_monotonic
            idle_seconds = effective_idle_seconds(
                get_idle_seconds(), now_monotonic, last_audible
            )
            closed = tracker.observe(utc_now(), now_monotonic, process_name, idle_seconds)
            _log_intervals(closed)
            recorder.record(closed, tracker.open_interval, now_monotonic)
            time.sleep(config.poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Tracker stopped by user")
    except Exception:
        logger.exception("Tracker stopped by an unexpected error")
        exit_code = 1

    try:
        now_monotonic = time.monotonic()
        closed = tracker.close(utc_now(), now_monotonic)
        _log_intervals(closed)
        # Also writes intervals that a failed write above left behind.
        recorder.record(closed, None, now_monotonic)
    except Exception:
        logger.exception("The last interval(s) could not be saved")
        exit_code = 1
    finally:
        database.dispose()
    return exit_code


def run_probe() -> int:
    """Print raw samples until Ctrl+C, for manual checks. Nothing is written to the log."""
    try:
        while True:
            process_name = get_foreground_process_name()
            print(
                f"process_name={process_name} idle_seconds={get_idle_seconds():.1f} "
                f"audible={is_process_audible(process_name)}",
                flush=True,
            )
            time.sleep(PROBE_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        return 0


def _log_intervals(intervals: list[Interval]) -> None:
    """Debug only: the log file must not become a second copy of the usage history."""
    for interval in intervals:
        logger.debug(format_interval(interval))


def format_interval(interval: Interval) -> str:
    """One line with local start and end times. Passive intervals have no process."""
    start = interval.start_time_utc.astimezone()
    end = interval.end_time_utc.astimezone()
    return (
        f"{interval.process_name or '-'} | {interval.activity_type} | "
        f"{start:%Y-%m-%d %H:%M:%S} - {end:%H:%M:%S} | {interval.duration_seconds:.1f}s"
    )
