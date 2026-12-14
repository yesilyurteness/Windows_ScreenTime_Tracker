"""Tracking loop: samples Windows and reports closed intervals."""

import logging
import time

from app.tracker.foreground import get_foreground_process_name
from app.tracker.idle_detector import get_idle_seconds
from app.tracker.intervals import Interval, IntervalTracker
from app.utils.config import Config
from app.utils.time_utils import utc_now

PROBE_INTERVAL_SECONDS = 1

logger = logging.getLogger(__name__)


def run_tracker(config: Config) -> int:
    """Track until Ctrl+C or an unexpected error. Returns the process exit code."""
    tracker = IntervalTracker(config.poll_interval_seconds, config.idle_threshold_seconds)
    logger.info("Tracker started, press Ctrl+C to stop")
    try:
        while True:
            closed = tracker.observe(
                utc_now(), time.monotonic(), get_foreground_process_name(), get_idle_seconds()
            )
            for interval in closed:
                logger.info(format_interval(interval))
            time.sleep(config.poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Tracker stopped by user")
        return 0
    except Exception:
        logger.exception("Tracker stopped by an unexpected error")
        return 1
    finally:
        for interval in tracker.close(utc_now(), time.monotonic()):
            logger.info(format_interval(interval))


def run_probe() -> int:
    """Print raw samples until Ctrl+C, for manual checks. Nothing is written to the log."""
    try:
        while True:
            print(
                f"process_name={get_foreground_process_name()} "
                f"idle_seconds={get_idle_seconds():.1f}",
                flush=True,
            )
            time.sleep(PROBE_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        return 0


def format_interval(interval: Interval) -> str:
    """One line with local start and end times. Passive intervals have no process."""
    start = interval.start_time_utc.astimezone()
    end = interval.end_time_utc.astimezone()
    return (
        f"{interval.process_name or '-'} | {interval.activity_type} | "
        f"{start:%Y-%m-%d %H:%M:%S} - {end:%H:%M:%S} | {interval.duration_seconds:.1f}s"
    )
