"""Reads whether the current Windows session is locked. No administrator rights are needed.

The notifications in system_monitor report changes only, so the tracker needs this once, at
its start.
"""

import ctypes
import logging
from ctypes import wintypes

_CURRENT_SESSION = 0xFFFFFFFF
_SESSION_INFO_EX = 25  # WTSSessionInfoEx, which pywin32 does not support.
# Checked on Windows 11. Any other value means that Windows does not know the state.
_LOCKED = 0
_UNLOCKED = 1

logger = logging.getLogger(__name__)


class _SessionInfo(ctypes.Structure):
    """The beginning of WTSINFOEXW. The rest contains the user name and is not read."""

    _fields_ = [
        ("level", wintypes.DWORD),
        ("padding", wintypes.DWORD),
        ("session_id", wintypes.ULONG),
        ("session_state", ctypes.c_int),
        ("session_flags", wintypes.LONG),
    ]


_wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
_wtsapi32.WTSQuerySessionInformationW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.DWORD),
]
_wtsapi32.WTSQuerySessionInformationW.restype = wintypes.BOOL
_wtsapi32.WTSFreeMemory.argtypes = [ctypes.c_void_p]
_wtsapi32.WTSFreeMemory.restype = None


def is_session_locked() -> bool | None:
    """None if Windows does not tell."""
    try:
        flags = _read_session_flags()
    except OSError as error:
        logger.debug("Lock state not available: %s", type(error).__name__)
        return None
    if flags not in (_LOCKED, _UNLOCKED):
        logger.debug("Lock state unknown to Windows: %s", flags)
        return None
    return flags == _LOCKED


def _read_session_flags() -> int:
    buffer, size = ctypes.c_void_p(), wintypes.DWORD()
    if not _wtsapi32.WTSQuerySessionInformationW(
        None, _CURRENT_SESSION, _SESSION_INFO_EX, ctypes.byref(buffer), ctypes.byref(size)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.cast(buffer, ctypes.POINTER(_SessionInfo)).contents.session_flags
    finally:
        _wtsapi32.WTSFreeMemory(buffer)
