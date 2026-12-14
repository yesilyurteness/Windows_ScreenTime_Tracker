"""Entry point for the screen time tracker."""

import argparse
import logging
import sys
from pathlib import Path

from app.tracker.engine import run_probe, run_tracker
from app.utils.config import ConfigError, load_config
from app.utils.logger import setup_logging

CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"

logger = logging.getLogger("screen_time_tracker")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Windows screen time tracker")
    parser.add_argument(
        "--probe",
        action="store_true",
        help="print the foreground process and idle time every second, without tracking",
    )
    args = parser.parse_args(argv)
    if args.probe:
        return run_probe()

    try:
        config = load_config(CONFIG_PATH)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1

    setup_logging(config.log_dir)
    # Resolved directories are not logged because they contain the Windows user name.
    logger.info(
        "Config loaded: poll_interval=%ss idle_threshold=%ss dashboard_host=%s",
        config.poll_interval_seconds,
        config.idle_threshold_seconds,
        config.dashboard_host,
    )
    return run_tracker(config)


if __name__ == "__main__":
    sys.exit(main())
