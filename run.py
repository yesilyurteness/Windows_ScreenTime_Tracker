"""Entry point for the screen time tracker."""

import argparse
import logging
import sys
from datetime import date, datetime
from pathlib import Path

from app.analytics.reports import format_summary
from app.analytics.usage import summarize_day
from app.database.connection import (
    DATABASE_ERRORS,
    DB_FILE_NAME,
    database_error_text,
    open_database,
)
from app.database.repository import read_intervals
from app.tracker.engine import run_probe, run_tracker
from app.utils.config import Config, ConfigError, load_config
from app.utils.logger import setup_logging
from app.utils.time_utils import local_day_bounds

CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"

logger = logging.getLogger("screen_time_tracker")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Windows screen time tracker")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--probe",
        action="store_true",
        help="print foreground process, idle time, audio state and system events, without tracking",
    )
    modes.add_argument(
        "--summary", action="store_true", help="print the usage summary of a day and exit"
    )
    parser.add_argument(
        "--date",
        type=_parse_day,
        metavar="YYYY-MM-DD",
        help="local day for --summary (default: today)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show closed intervals and system events"
    )
    args = parser.parse_args(argv)
    if args.date and not args.summary:
        parser.error("--date requires --summary")
    if args.probe:
        return run_probe()

    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1

    if args.summary:
        return print_summary(config, args.date or date.today())

    setup_logging(config.log_dir, verbose=args.verbose)
    # Resolved directories are not logged because they contain the Windows user name.
    logger.info(
        "Config loaded: poll_interval=%ss idle_threshold=%ss checkpoint_interval=%ss "
        "dashboard_host=%s",
        config.poll_interval_seconds,
        config.idle_threshold_seconds,
        config.checkpoint_interval_seconds,
        config.dashboard_host,
    )
    return run_tracker(config)


def print_summary(config: Config, day: date) -> int:
    """Print the summary of a local day. Works with and without a running tracker.

    Open rows are left alone, because they may belong to a running tracker.
    """
    start, end = local_day_bounds(day)
    intervals = []
    try:
        if (config.data_dir / DB_FILE_NAME).exists():
            database = open_database(config.data_dir)
            with database.connect() as connection:
                intervals = read_intervals(connection, start, end)
            database.dispose()
    except DATABASE_ERRORS as error:
        print(f"Cannot read the database: {database_error_text(error)}", file=sys.stderr)
        return 1
    print(format_summary(day, summarize_day(intervals, start, end)))
    return 0


def _parse_day(value: str) -> date:
    try:
        day = datetime.strptime(value, "%Y-%m-%d").date()
        local_day_bounds(day)  # Windows cannot convert some very early or late days.
    except (ValueError, OverflowError, OSError) as error:
        raise argparse.ArgumentTypeError(f"not a valid day: {value!r}") from error
    return day


if __name__ == "__main__":
    sys.exit(main())
