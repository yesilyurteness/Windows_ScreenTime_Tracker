"""Logging to the console, if there is one, and to a rotating file.

Never log window titles, URLs or typed text. The path of the user profile, which contains
the Windows user name, is replaced in every line, including tracebacks.
"""

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "tracker.log"
# The supervisor needs its own file. Windows cannot rotate a file that two processes use.
SUPERVISOR_LOG_FILE_NAME = "supervisor.log"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3
# For errors that occur before the configured folder is known.
DEFAULT_LOG_DIR = (
    Path(os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"))
    / "ScreenTimeTracker"
    / "logs"
)


def mask_profile_path(text: str) -> str:
    """Replace the profile path, also with other separators, doubled backslashes or case."""
    profile = os.path.expanduser("~")
    if not os.path.isabs(profile):  # Unknown. Logging must work anyway.
        return text
    parts = [re.escape(part) for part in re.split(r"[\\/]+", profile) if part]
    # The end must not be in the middle of a longer folder name.
    pattern = r"[\\/]+".join(parts) + r"(?![\w-]|\.\w)"
    return re.sub(pattern, lambda _: "%USERPROFILE%", text, flags=re.IGNORECASE)


class MaskingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return mask_profile_path(super().format(record))


def setup_logging(
    log_dir: Path, verbose: bool = False, file_name: str = LOG_FILE_NAME
) -> None:
    """With verbose, debug lines are shown on the console. They never go to the file.

    Debug lines contain the tracked intervals, which belong only in the database.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / file_name,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    handlers: list[logging.Handler] = [file_handler]
    if sys.stderr is not None:  # It is None under pythonw.
        handlers.append(logging.StreamHandler())
    formatter = MaskingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        handlers=handlers,
        force=True,  # Replace existing handlers so repeated calls do not duplicate lines.
    )
    # comtypes writes dozens of debug lines for every audio check.
    logging.getLogger("comtypes").setLevel(logging.INFO)
