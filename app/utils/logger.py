"""Logging to the console and a rotating file.

Never log window titles, URLs, typed text or resolved user paths.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "tracker.log"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3


def setup_logging(log_dir: Path, verbose: bool = False) -> None:
    """With verbose, debug lines are shown on the console. They never go to the file.

    Debug lines contain the tracked intervals, which belong only in the database.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / LOG_FILE_NAME,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), file_handler],
        force=True,  # Replace existing handlers so repeated calls do not duplicate lines.
    )
    # comtypes writes dozens of debug lines for every audio check.
    logging.getLogger("comtypes").setLevel(logging.INFO)
