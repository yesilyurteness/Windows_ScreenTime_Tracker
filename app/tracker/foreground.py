"""Foreground process detection.

Only the process name is read, never the window title or the executable path.
"""

import logging

import psutil
import win32gui
import win32process

logger = logging.getLogger(__name__)


def get_foreground_process_name() -> str | None:
    """Return the foreground process name, or None if it cannot be determined."""
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        logger.debug("No foreground window")
        return None

    thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
    # For a window that no longer exists, Windows returns thread id 0 and pywin32 does not
    # raise. The pid is then an arbitrary number and must not be used.
    if not thread_id:
        logger.debug("Foreground window closed before its process was read")
        return None

    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied) as error:
        logger.debug("Foreground process not readable: %s", type(error).__name__)
        return None
