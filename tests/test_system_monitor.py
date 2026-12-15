import time
from datetime import datetime, timezone

import pytest
import win32con
import win32gui

from app.tracker import system_monitor
from app.tracker.system_monitor import WM_WTSSESSION_CHANGE, SystemMonitor

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
LOGOFF_FLAG = 0x80000000


@pytest.fixture
def monitor(monkeypatch):
    """A monitor that is not started. Its handlers are called directly."""
    monkeypatch.setattr(system_monitor, "STOP_WAIT_SECONDS", 0)
    monkeypatch.setattr(system_monitor, "utc_now", lambda: NOW)
    return SystemMonitor()


def received(monitor):
    return [(event.event_type, event.source) for event in monitor.wait(0)]


@pytest.mark.parametrize(
    ("code", "event_type"),
    [
        (1, "console_connect"),
        (2, "console_disconnect"),
        (5, "logon"),
        (6, "logoff"),
        (7, "lock"),
        (8, "unlock"),
    ],
)
def test_session_messages(monitor, code, event_type):
    monitor._on_session_change(0, WM_WTSSESSION_CHANGE, code, 1)
    assert received(monitor) == [(event_type, "wts")]


def test_one_wake_up_is_one_resume_event(monitor):
    for code in (
        win32con.PBT_APMSUSPEND,
        win32con.PBT_APMRESUMESUSPEND,
        win32con.PBT_APMRESUMEAUTOMATIC,
        win32con.PBT_APMPOWERSTATUSCHANGE,
    ):
        assert monitor._on_power(0, win32con.WM_POWERBROADCAST, code, 0) == 1
    assert received(monitor) == [("suspend", "power"), ("resume", "power")]


@pytest.mark.parametrize(
    ("flags", "event_type"),
    [
        (0, "shutdown"),
        (LOGOFF_FLAG, "logoff"),
        (LOGOFF_FLAG - 2**32, "logoff"),  # The same bits as a negative number.
        (1, "close_request"),
    ],
)
def test_end_session_messages(monitor, flags, event_type):
    monitor._on_end_session(0, win32con.WM_ENDSESSION, 1, flags)
    (event,) = monitor.wait(0)
    assert (event.event_type, event.source, event.is_stop) == (event_type, "endsession", True)


def test_cancelled_shutdown_is_not_an_event(monitor):
    monitor._on_end_session(0, win32con.WM_ENDSESSION, 0, 0)
    assert received(monitor) == []


@pytest.mark.parametrize(
    ("control_type", "event_type"), [(2, "close_request"), (5, "logoff"), (6, "shutdown")]
)
def test_console_events(monitor, control_type, event_type):
    assert monitor._on_console(control_type) is True
    (event,) = monitor.wait(0)
    assert (event.event_type, event.source, event.is_stop) == (event_type, "console", True)


@pytest.mark.parametrize("control_type", [0, 1])
def test_ctrl_c_and_ctrl_break_are_left_to_python(monitor, control_type):
    assert monitor._on_console(control_type) is False
    assert received(monitor) == []


def test_events_have_the_time_of_the_notification(monitor):
    before = time.monotonic()
    monitor._on_session_change(0, WM_WTSSESSION_CHANGE, 7, 1)
    after = time.monotonic()
    (event,) = monitor.wait(0)
    assert event.time_utc == NOW
    assert before <= event.monotonic <= after
    assert not event.is_stop


def test_wait_returns_all_events_in_order_or_nothing(monitor):
    assert monitor.wait(0.01) == []
    monitor._on_session_change(0, WM_WTSSESSION_CHANGE, 7, 1)
    monitor._on_session_change(0, WM_WTSSESSION_CHANGE, 8, 1)
    assert received(monitor) == [("lock", "wts"), ("unlock", "wts")]


def test_handlers_keep_waiting_after_a_stop_event(monitor):
    monitor._on_console(2)
    monitor.stop()
    assert not monitor._released.is_set()


@pytest.mark.parametrize("function", ["RegisterClass", "CreateWindow", "PumpMessages"])
def test_failure_is_logged_and_reported(monitor, monkeypatch, caplog, function):
    def fail(*args):
        raise OSError("not available")

    monkeypatch.setattr(win32gui, function, fail)
    monitor.start()
    assert [event.event_type for event in monitor.wait(5)] == ["monitor_failed"]
    assert "no longer available" in caplog.text
    monitor.stop()


def wait_for_window(monitor):
    deadline = time.monotonic() + 5
    while monitor._hwnd is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert monitor._hwnd


def test_real_window_receives_messages_and_closes(caplog):
    for _ in range(2):  # The window class can be registered again.
        monitor = SystemMonitor()
        monitor.start()
        wait_for_window(monitor)
        win32gui.SendMessage(monitor._hwnd, WM_WTSSESSION_CHANGE, 7, 1)
        win32gui.SendMessage(
            monitor._hwnd, win32con.WM_POWERBROADCAST, win32con.PBT_APMSUSPEND, 0
        )
        assert received(monitor) == [("lock", "wts"), ("suspend", "power")]
        # Agreeing to a shutdown is the default answer and does not end tracking.
        assert win32gui.SendMessage(monitor._hwnd, win32con.WM_QUERYENDSESSION, 0, 0)
        monitor.stop()
        assert not monitor._thread.is_alive()
        assert monitor.wait(0) == []
    assert caplog.records == []


def test_unexpected_end_of_the_message_loop_is_reported(caplog):
    monitor = SystemMonitor()
    monitor.start()
    wait_for_window(monitor)
    win32gui.PostMessage(monitor._hwnd, win32con.WM_CLOSE, 0, 0)
    assert [event.event_type for event in monitor.wait(5)] == ["monitor_failed"]
    monitor.stop()
