"""Entry point for the screen time tracker and the dashboard."""

import argparse
import ctypes
import logging
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from app.utils.environment import find_problems
from app.utils.logger import (
    DEFAULT_LOG_DIR,
    LOG_FILE_NAME,
    SUPERVISOR_LOG_FILE_NAME,
    setup_logging,
)

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_DIR / "config.yaml"
MAX_REPORT_DAYS = 366
_MB_ICONERROR = 0x10

logger = logging.getLogger("screen_time_tracker")


def report_startup_errors(errors: list[str], file_name: str = LOG_FILE_NAME) -> int:
    """Log why nothing was started. Without a console, the log is the only place to see it.

    Returns the process exit code.
    """
    try:
        setup_logging(DEFAULT_LOG_DIR, file_name=file_name)
    except OSError as error:
        print(f"Cannot write the log file: {error.strerror}", file=sys.stderr)
        print(*errors, sep="\n", file=sys.stderr)
        return 1
    for error in errors:
        logger.error("Not started: %s", error)
    return 1


# Outside .venv the packages are missing, and these imports fail before main() could log it.
try:
    from app.analytics.reports import format_sessions, format_summary
    from app.analytics.sessions import build_history, report_day
    from app.analytics.usage import summarize_day
    from app.dashboard import server
    from app.database.connection import (
        DATABASE_ERRORS,
        DB_FILE_NAME,
        database_error_text,
        open_database,
    )
    from app.database.repository import (
        first_record_time,
        last_interval,
        read_intervals,
        read_system_events,
    )
    from app.tracker.engine import run_probe, run_tracker
    from app.tracker.event_log import import_events
    from app.tracker.instance import (
        Instance,
        StopResult,
        StopSignal,
        is_running,
        is_stop_signal_present,
        request_stop,
    )
    from app.tracker.supervisor import run_supervisor, tracker_interpreter
    from app.utils import autostart
    from app.utils.config import Config, ConfigError, load_config
    from app.utils.time_utils import local_day_bounds, utc_now
except ImportError as import_error:
    if __name__ != "__main__":
        raise
    sys.exit(report_startup_errors(find_problems(PROJECT_DIR) or [str(import_error)]))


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
    modes.add_argument(
        "--status",
        action="store_true",
        help="show whether the tracker runs, the last interval and the autostart task and exit",
    )
    modes.add_argument(
        "--stop", action="store_true", help="stop the running tracker, save its data and exit"
    )
    modes.add_argument(
        "--supervise",
        action="store_true",
        help="run the tracker and restart it after a crash (used by the autostart task)",
    )
    modes.add_argument(
        "--dashboard",
        action="store_true",
        help="open the dashboard in the browser; its server ends after the last tab is closed",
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
    if args.stop:
        return stop_tracker()
    if args.supervise:
        return start_supervisor()
    if args.dashboard:
        return start_dashboard()
    if not (args.summary or args.import_events or args.sessions or args.status):
        return start_tracker(args.verbose)

    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1

    if args.summary:
        return print_summary(config, args.date or date.today())
    if args.import_events:
        return import_event_log(config)
    if args.status:
        return print_status(config)
    last = args.date or date.today()
    ages = reversed(range(args.days or 1))
    return print_sessions(config, [last - timedelta(days=age) for age in ages])


def start_tracker(verbose: bool) -> int:
    problems = find_problems(PROJECT_DIR)
    if problems:
        return report_startup_errors(problems)
    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        return report_startup_errors([f"Configuration error: {error}"])

    setup_logging(config.log_dir, verbose=verbose)
    # Resolved directories are not logged because they contain the Windows user name.
    logger.info(
        "Config loaded: poll_interval=%ss idle_threshold=%ss checkpoint_interval=%ss "
        "dashboard_host=%s",
        config.poll_interval_seconds,
        config.idle_threshold_seconds,
        config.checkpoint_interval_seconds,
        config.dashboard_host,
    )
    try:
        # The signal comes first, so that --stop works as soon as the tracker is running.
        with StopSignal() as stop:
            instance = Instance.acquire()
            if instance is None:
                logger.info("Another tracker is already running, nothing to do")
                return 0
            with instance:
                return run_tracker(config, stop.is_set)
    except Exception:
        logger.exception("Tracker ended by an unexpected error")
        return 1


def start_supervisor() -> int:
    problems = find_problems(PROJECT_DIR)
    if problems:
        return report_startup_errors(problems, SUPERVISOR_LOG_FILE_NAME)
    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        return report_startup_errors([f"Configuration error: {error}"], SUPERVISOR_LOG_FILE_NAME)

    setup_logging(config.log_dir, file_name=SUPERVISOR_LOG_FILE_NAME)
    logger.info("Supervisor started")
    try:
        with StopSignal() as stop:
            return run_supervisor([tracker_interpreter(), str(PROJECT_DIR / "run.py")], stop)
    except Exception:
        logger.exception("Supervisor ended by an unexpected error")
        return 1


def start_dashboard() -> int:
    problems = find_problems(PROJECT_DIR)
    if problems:
        return _report_dashboard_errors(problems)
    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        return _report_dashboard_errors([f"Configuration error: {error}"])

    os.chdir(PROJECT_DIR)  # Streamlit looks for .streamlit in the current folder.
    try:
        result = server.open_dashboard(config)
    except Exception as error:
        logger.exception("Dashboard ended by an unexpected error")
        return _report_dashboard_errors([f"Unexpected error: {type(error).__name__}"])
    if result is server.Result.FAILED:
        error = f"The server does not answer. Port {server.PORT} may be used by another program."
        return _report_dashboard_errors([error])
    return 0


def _report_dashboard_errors(errors: list[str]) -> int:
    """The shortcut has no console, so the reason is also shown in a window."""
    code = report_startup_errors(errors, server.LOG_FILE_NAME)
    if sys.stderr is None:
        text = "\n".join(["The dashboard cannot be opened.", "", *errors])
        ctypes.windll.user32.MessageBoxW(None, text, "Screen Time", _MB_ICONERROR)
    return code


def stop_tracker() -> int:
    """Does not read the configuration, so it also works after a faulty change to it."""
    try:
        result = request_stop()
    except Exception as error:
        print(f"Cannot stop the tracker: {type(error).__name__}", file=sys.stderr)
        return 1
    if result is StopResult.TIMED_OUT:
        print("The tracker did not stop in time. Try again or check the log.", file=sys.stderr)
        return 1
    stopped = result is StopResult.STOPPED
    print("Tracker stopped" if stopped else "The tracker is not running")
    return 0


def print_status(config: Config) -> int:
    if is_running():
        tracker = "running"
    elif is_stop_signal_present():
        tracker = "not running, the supervisor is starting or waiting to restart it"
    else:
        tracker = "not running"

    last = None
    try:
        if (config.data_dir / DB_FILE_NAME).exists():
            database = open_database(config.data_dir)
            with database.connect() as connection:
                last = last_interval(connection)
            database.dispose()
    except DATABASE_ERRORS as error:
        print(f"Cannot read the database: {database_error_text(error)}", file=sys.stderr)
        return 1
    interval = "nothing recorded yet"
    if last:
        start, end, status = last
        interval = f"{start.astimezone():%Y-%m-%d %H:%M:%S} - {end.astimezone():%H:%M:%S}, {status}"
        if status == "open":
            interval += " (end of the last checkpoint)"

    print(f"Tracker        {tracker}")
    print(f"Last interval  {interval}")
    print(f"Autostart      {_autostart_text()}")
    return 0


def _autostart_text() -> str:
    try:
        task = autostart.read_task()
    except Exception as error:
        return f"unknown, Task Scheduler cannot be read ({type(error).__name__})"
    if task is None:
        return "not installed"
    text = "installed" if task.enabled else "installed but disabled"
    if task.missing:
        missing = "".join(f"\n  missing: {path}" for path in task.missing)
        return f"{text}, but it cannot start. Run scripts\\install_autostart.ps1 again.{missing}"
    return text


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
            first_record = first_record_time(connection)
        database.dispose()
    except DATABASE_ERRORS as error:
        print(f"Cannot read the database: {database_error_text(error)}", file=sys.stderr)
        return 1
    history = build_history(events, intervals, now, first_record)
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
