"""Single-instance guard and stop signal, shared by all processes of the Windows session.

Both are named Windows objects. Windows removes them when the last process that holds them
ends, so a crash leaves nothing behind.
"""

import enum
import time

import pywintypes
import win32con
import win32event
import winerror

# "Local\" limits a name to the current Windows session.
MUTEX_NAME = r"Local\ScreenTimeTracker.Instance"
DASHBOARD_MUTEX_NAME = r"Local\ScreenTimeTracker.Dashboard"
STOP_EVENT_NAME = r"Local\ScreenTimeTracker.Stop"

STOP_TIMEOUT_SECONDS = 30
_POLL_SECONDS = 0.1


class StopResult(enum.Enum):
    NOT_RUNNING = enum.auto()
    STOPPED = enum.auto()
    TIMED_OUT = enum.auto()


class Instance:
    """The right to be the running tracker or dashboard, until the process ends or close()."""

    def __init__(self, handle: object) -> None:
        self._handle = handle

    @classmethod
    def acquire(cls, name: str | None = None) -> "Instance | None":
        """None if another one is running. Without a name, this is about the tracker.

        Ownership decides, not existence, because is_running() in another process opens the
        mutex for a moment and must not keep a starting tracker away.
        """
        handle = win32event.CreateMutex(None, False, name or MUTEX_NAME)
        # WAIT_ABANDONED means that the previous process was killed.
        if win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT:
            handle.Close()
            return None
        return cls(handle)

    def close(self) -> None:
        win32event.ReleaseMutex(self._handle)
        self._handle.Close()

    def __enter__(self) -> "Instance":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class StopSignal:
    """Receives --stop. Held by the tracker and by the supervisor.

    It is never reset. A new one exists only after every holder of the old one has ended.
    """

    def __init__(self) -> None:
        self._handle = win32event.CreateEvent(None, True, False, STOP_EVENT_NAME)

    def is_set(self) -> bool:
        return self.wait(0)

    def wait(self, seconds: float) -> bool:
        result = win32event.WaitForSingleObject(self._handle, int(seconds * 1000))
        return result == win32event.WAIT_OBJECT_0

    def close(self) -> None:
        self._handle.Close()

    def __enter__(self) -> "StopSignal":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def is_running() -> bool:
    return _exists(win32event.OpenMutex, MUTEX_NAME)


def is_stop_signal_present() -> bool:
    """True while a tracker or a supervisor runs, even if it is only waiting to restart."""
    return _exists(win32event.OpenEvent, STOP_EVENT_NAME)


def request_stop(timeout: float = STOP_TIMEOUT_SECONDS) -> StopResult:
    """Ask the tracker and its supervisor to end, and wait until both have ended."""
    try:
        handle = win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, STOP_EVENT_NAME)
    except pywintypes.error as error:
        if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
            return StopResult.NOT_RUNNING
        raise
    win32event.SetEvent(handle)
    handle.Close()  # An open handle would keep the event alive.
    deadline = time.monotonic() + timeout
    while is_stop_signal_present() or is_running():
        if time.monotonic() >= deadline:
            return StopResult.TIMED_OUT
        time.sleep(_POLL_SECONDS)
    return StopResult.STOPPED


def _exists(open_object, name: str) -> bool:
    try:
        open_object(win32con.SYNCHRONIZE, False, name).Close()
    except pywintypes.error as error:
        # Any other error, such as "access denied", is about an object that exists.
        return error.winerror != winerror.ERROR_FILE_NOT_FOUND
    return True
