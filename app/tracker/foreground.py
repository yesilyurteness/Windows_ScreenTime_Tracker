"""Foreground process detection.

Only the process name and the window handle are read here, never the window title or the
executable path. browser.py reads the title of browser windows, and icons.py the executable
path of a process to take its icon. Both keep them in memory only.
"""

import logging

import psutil
import win32gui
import win32process

# Microsoft Store (UWP) applications are shown inside a window owned by this process.
UWP_FRAME_HOST = "applicationframehost.exe"

logger = logging.getLogger(__name__)

_window_missing = False


def get_foreground_process_name() -> str | None:
    """Return the foreground process name, or None if it cannot be determined."""
    return get_foreground_window()[1]


def get_foreground_window() -> tuple[int | None, str | None]:
    """Return the foreground window handle and its process name. Either can be None."""
    global _window_missing
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        if not _window_missing:  # It can stay missing for minutes, with one check per second.
            logger.debug("No foreground window")
        _window_missing = True
        return None, None
    _window_missing = False

    thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
    # For a window that no longer exists, Windows returns thread id 0 and pywin32 does not
    # raise. The pid is then an arbitrary number and must not be used.
    if not thread_id:
        logger.debug("Foreground window closed before its process was read")
        return None, None

    name = _process_name(pid)
    if name is None or name.lower() != UWP_FRAME_HOST:
        return hwnd, name
    return hwnd, _hosted_process_name(hwnd, pid) or name


def _hosted_process_name(frame_hwnd: int, frame_pid: int) -> str | None:
    """Return the process name of the application inside a UWP frame window.

    The application's own window is a child of the frame but belongs to another process.
    It can be missing, for example while the application is starting or suspended.
    """
    app_pid = None

    def visit(child_hwnd: int, _: object) -> bool:
        nonlocal app_pid
        thread_id, pid = win32process.GetWindowThreadProcessId(child_hwnd)
        if thread_id and pid != frame_pid:
            app_pid = pid
        return app_pid is None  # Returning False stops the search.

    win32gui.EnumChildWindows(frame_hwnd, visit, None)
    if app_pid is None:
        logger.debug("No application window found inside the UWP frame")
        return None
    return _process_name(app_pid)


def _process_name(pid: int) -> str | None:
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied) as error:
        logger.debug("Process not readable: %s", type(error).__name__)
        return None
