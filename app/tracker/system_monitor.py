"""Receives lock, sleep and shutdown notifications from Windows while the tracker runs.

Session and power messages go to a hidden window with its own thread. It must be a normal
top-level window: a message-only window receives session messages but no power messages.
No administrator rights are needed.
"""

import logging
import queue
import threading
import time
from dataclasses import dataclass
from datetime import datetime

import win32api
import win32con
import win32gui
import win32ts

from app.utils.time_utils import utc_now

LOCK = "lock"
UNLOCK = "unlock"
SUSPEND = "suspend"
RESUME = "resume"
LOGOFF = "logoff"
SHUTDOWN = "shutdown"
CLOSE_REQUEST = "close_request"
LOGON = "logon"
# Only from the event log.
OS_START = "os_start"
OS_STOP = "os_stop"
SHUTDOWN_REQUEST = "shutdown_request"
UNEXPECTED_STOP = "unexpected_stop"
# Not a Windows event and never stored: no more events will arrive.
MONITOR_FAILED = "monitor_failed"

WTS = "wts"
POWER = "power"
ENDSESSION = "endsession"
CONSOLE = "console"
EVENTLOG = "eventlog"
INTERNAL = "internal"

# Windows ends the process about 5 seconds after a shutdown notification.
STOP_WAIT_SECONDS = 4

# pywin32 does not define these.
WM_WTSSESSION_CHANGE = 0x02B1
ENDSESSION_CLOSEAPP = 0x00000001
ENDSESSION_LOGOFF = 0x80000000

_SESSION_EVENTS = {
    1: "console_connect",
    2: "console_disconnect",
    5: LOGON,
    6: LOGOFF,
    7: LOCK,
    8: UNLOCK,
}
# After waking, Windows can send PBT_APMRESUMESUSPEND as well. This one is always sent.
_POWER_EVENTS = {
    win32con.PBT_APMSUSPEND: SUSPEND,
    win32con.PBT_APMRESUMEAUTOMATIC: RESUME,
}
_CONSOLE_EVENTS = {
    win32con.CTRL_CLOSE_EVENT: CLOSE_REQUEST,
    win32con.CTRL_LOGOFF_EVENT: LOGOFF,
    win32con.CTRL_SHUTDOWN_EVENT: SHUTDOWN,
}
_WINDOW_CLASS = "ScreenTimeTrackerEvents"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SystemEvent:
    """A notification, with the time at which it was received."""

    event_type: str
    time_utc: datetime
    monotonic: float
    source: str
    description: str | None = None

    @property
    def is_stop(self) -> bool:
        """True if Windows is about to end this process."""
        return self.source in (ENDSESSION, CONSOLE)


@dataclass(frozen=True)
class StoredEvent:
    """An event from the database, received by the tracker or imported from the event log."""

    event_type: str
    time_utc: datetime
    source: str
    description: str | None = None

    @property
    def detail(self) -> str | None:
        """The text after the provider and ID: "Kernel-Power 109: restart" is a restart."""
        return (self.description or "").partition(": ")[2] or None


class SystemMonitor:
    """Collects events in a thread. The tracking loop reads them with wait()."""

    def __init__(self) -> None:
        self._events: queue.SimpleQueue[SystemEvent] = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, name="system-monitor", daemon=True)
        self._hwnd: int | None = None
        self._stopping = False
        self._stop_received = False
        # Never set during a shutdown: the process exits while the handlers still wait.
        self._released = threading.Event()
        # pywin32 finds a handler by identity, and each self._on_console is a new object.
        self._console_handler = self._on_console

    def start(self) -> None:
        """Errors are logged, not raised. Tracking also works without events."""
        try:
            win32api.SetConsoleCtrlHandler(self._console_handler, True)
        except Exception:
            logger.exception("Console close events are not available")
        self._thread.start()

    def wait(self, timeout: float) -> list[SystemEvent]:
        """Wait for events and return them in order. Empty after the timeout."""
        events = []
        try:
            events.append(self._events.get(timeout=timeout))
            while True:
                events.append(self._events.get_nowait())
        except queue.Empty:
            return events

    def stop(self) -> None:
        """Close the window. Does nothing while Windows waits for this process to end.

        Windows can end the process as soon as a handler returns, so the handlers keep
        waiting until the process has exited by itself.
        """
        if self._stop_received:
            return
        self._stopping = True
        self._released.set()
        try:
            win32api.SetConsoleCtrlHandler(self._console_handler, False)
            if self._hwnd:
                win32gui.PostMessage(self._hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception as error:
            logger.debug("System monitor not closed cleanly: %s", type(error).__name__)
        self._thread.join(timeout=1)

    def _run(self) -> None:
        try:
            self._pump_messages()
            if not self._stopping:
                raise RuntimeError("The message loop ended")
        except Exception:
            logger.exception("Lock, sleep and shutdown events are no longer available")
            self._put(MONITOR_FAILED, INTERNAL)

    def _pump_messages(self) -> None:
        window_class = win32gui.WNDCLASS()
        window_class.lpszClassName = _WINDOW_CLASS
        window_class.hInstance = win32api.GetModuleHandle(None)
        window_class.lpfnWndProc = {
            WM_WTSSESSION_CHANGE: self._on_session_change,
            win32con.WM_POWERBROADCAST: self._on_power,
            win32con.WM_ENDSESSION: self._on_end_session,
            win32con.WM_DESTROY: self._on_destroy,
        }
        win32gui.RegisterClass(window_class)
        hwnd = None
        try:
            hwnd = win32gui.CreateWindow(
                _WINDOW_CLASS, "", 0, 0, 0, 0, 0, 0, 0, window_class.hInstance, None
            )
            win32ts.WTSRegisterSessionNotification(hwnd, win32ts.NOTIFY_FOR_THIS_SESSION)
            self._hwnd = hwnd
            win32gui.PumpMessages()
        finally:
            self._hwnd = None
            if hwnd and win32gui.IsWindow(hwnd):  # Still there after an error.
                win32gui.DestroyWindow(hwnd)
            win32gui.UnregisterClass(_WINDOW_CLASS, window_class.hInstance)

    def _on_session_change(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if wparam in _SESSION_EVENTS:
            self._put(_SESSION_EVENTS[wparam], WTS)
        return 0

    def _on_power(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if wparam in _POWER_EVENTS:
            self._put(_POWER_EVENTS[wparam], POWER)
        return 1

    def _on_end_session(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        """wparam is 0 if another application cancelled the shutdown."""
        if wparam:
            if lparam & ENDSESSION_CLOSEAPP:
                self._put_stop(CLOSE_REQUEST, ENDSESSION, "Requested by an installer or update")
            elif lparam & ENDSESSION_LOGOFF:
                self._put_stop(LOGOFF, ENDSESSION)
            else:
                self._put_stop(SHUTDOWN, ENDSESSION, "Shutdown or restart")
        return 0

    def _on_destroy(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        win32ts.WTSUnRegisterSessionNotification(hwnd)
        win32gui.PostQuitMessage(0)
        return 0

    def _on_console(self, control_type: int) -> bool:
        """Runs in a thread created by Windows. Ctrl+C is left to Python."""
        if control_type not in _CONSOLE_EVENTS:
            return False
        self._put_stop(_CONSOLE_EVENTS[control_type], CONSOLE)
        return True

    def _put(self, event_type: str, source: str, description: str | None = None) -> None:
        self._events.put(
            SystemEvent(event_type, utc_now(), time.monotonic(), source, description)
        )

    def _put_stop(self, event_type: str, source: str, description: str | None = None) -> None:
        """Report the event and keep Windows waiting while the tracker saves and exits."""
        self._stop_received = True
        self._put(event_type, source, description)
        self._released.wait(STOP_WAIT_SECONDS)
