"""Entry point for the screen time tracker."""

import argparse
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from app.analytics.reports import format_sessions, format_summary
from app.analytics.sessions import build_history, report_day
from app.analytics.usage import summarize_day
from app.database.connection import (
    DATABASE_ERRORS,
    DB_FILE_NAME,
    database_error_text,
    open_database,
)
from app.database.repository import read_intervals, read_system_events
from app.tracker.engine import run_probe, run_tracker
from app.tracker.event_log import import_events
from app.utils.config import Config, ConfigError, load_config
from app.utils.logger import setup_logging
from app.utils.time_utils import local_day_bounds, utc_now

MAX_REPORT_DAYS = 366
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
    modes.add_argument(
        "--sessions",
        action="store_true",
        help="import new events, print computer runs, user sessions and tracker coverage and exit",
    )
    modes.add_argument(
        "--import-events",
        action="store_true",
        help="import start, stop, sleep and sign-in events from the Windows event log and exit",
    )
    days = parser.add_mutually_exclusive_group()
    days.add_argument(
        "--date",
        type=_parse_day,
        metavar="YYYY-MM-DD",
        help="local day for --summary or --sessions (default: today)",
    )
    days.add_argument(
        "--days",
        type=_parse_day_count,
        metavar="N",
        help="show the last N days with --sessions, including today",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show closed intervals and system events"
    )
    args = parser.parse_args(argv)
    if args.date and not (args.summary or args.sessions):
        parser.error("--date requires --summary or --sessions")
    if args.days and not args.sessions:
        parser.error("--days requires --sessions")
    if args.probe:
        return run_probe()

    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1

    if args.summary:
        return print_summary(config, args.date or date.today())
    if args.import_events:
        return import_event_log(config)
    if args.sessions:
        last = args.date or date.today()
        ages = reversed(range(args.days or 1))
        return print_sessions(config, [last - timedelta(days=age) for age in ages])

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


def import_event_log(config: Config) -> int:
    """Import events from the Windows event log. Works with and without a running tracker."""
    try:
        database = open_database(config.data_dir)
    except DATABASE_ERRORS as error:
        print(f"Cannot open the database: {database_error_text(error)}", file=sys.stderr)
        return 1
    try:
        count = import_events(database)
    except Exception as error:
        print(f"Cannot import the Windows event log: {type(error).__name__}", file=sys.stderr)
        return 1
    finally:
        database.dispose()
    print(f"{count} new event(s) imported from the Windows event log")
    return 0


def print_sessions(config: Config, days: list[date]) -> int:
    """Print the sessions of local days, in the given order.

    New events are imported first. Otherwise a shutdown after the last start of the tracker
    would be missing, and the computer would seem to be still running.
    """
    if not (config.data_dir / DB_FILE_NAME).exists():
        print("Nothing recorded yet. Start the tracker or run --import-events first.")
        return 0
    try:
        database = open_database(config.data_dir)
        try:
            import_events(database)
        except Exception as error:
            print(
                f"Windows event log not imported ({type(error).__name__}). "
                "The report may be incomplete.",
                file=sys.stderr,
            )
        now = utc_now()
        # Intervals after the last day show whether the tracker was started again.
        start = local_day_bounds(days[0])[0] - timedelta(days=1)
        with database.connect() as connection:
            events = read_system_events(connection)
            intervals = read_intervals(connection, start, now + timedelta(days=1))
        database.dispose()
    except DATABASE_ERRORS as error:
        print(f"Cannot read the database: {database_error_text(error)}", file=sys.stderr)
        return 1
    history = build_history(events, intervals, now)
    print("\n\n\n".join(format_sessions(report_day(day, history)) for day in days))
    return 0


def _parse_day_count(value: str) -> int:
    count = int(value) if value.isdecimal() else 0
    if not 1 <= count <= MAX_REPORT_DAYS:
        raise argparse.ArgumentTypeError(f"not a number from 1 to {MAX_REPORT_DAYS}: {value!r}")
    return count


def _parse_day(value: str) -> date:
    try:
        day = datetime.strptime(value, "%Y-%m-%d").date()
        local_day_bounds(day)  # Windows cannot convert some very early or late days.
    except (ValueError, OverflowError, OSError) as error:
        raise argparse.ArgumentTypeError(f"not a valid day: {value!r}") from error
    return day


if __name__ == "__main__":
    sys.exit(main())
