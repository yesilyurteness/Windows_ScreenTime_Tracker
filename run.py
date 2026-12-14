"""Entry point for the screen time tracker."""

import logging
import sys
from pathlib import Path

from app.utils.config import ConfigError, load_config
from app.utils.logger import setup_logging

CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"

logger = logging.getLogger("screen_time_tracker")


def main() -> int:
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
    logger.info("tracker not implemented yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
