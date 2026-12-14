"""Logging to the console and a rotating file.

Never log window titles, URLs, typed text or resolved user paths.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "tracker.log"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                log_dir / LOG_FILE_NAME,
                maxBytes=MAX_BYTES,
                backupCount=BACKUP_COUNT,
                encoding="utf-8",
            ),
        ],
        force=True,  # Replace existing handlers so repeated calls do not duplicate lines.
    )
