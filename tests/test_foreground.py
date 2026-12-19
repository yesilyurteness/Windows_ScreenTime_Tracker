import logging

import psutil
import pytest

from app.tracker import foreground


@pytest.fixture
def windows(monkeypatch):
    """Fake the Windows calls: window handle, (thread id, pid) and process lookup."""

    def _set(hwnd=10, thread_pid=(20, 30), process=None):
        monkeypatch.setattr(foreground.win32gui, "GetForegroundWindow", lambda: hwnd)
        monkeypatch.setattr(
            foreground.win32process, "GetWindowThreadProcessId", lambda _: thread_pid
        )
        monkeypatch.setattr(foreground.psutil, "Process", process or _unexpected)

    return _set


def _unexpected(pid):
    raise AssertionError("process lookup was not expected")


class FakeProcess:
    def __init__(self, pid):
        assert pid == 30

    def name(self):
        return "chrome.exe"


def test_returns_process_name(windows):
    windows(process=FakeProcess)
    assert foreground.get_foreground_process_name() == "chrome.exe"


def test_no_foreground_window(windows):
    windows(hwnd=0)
    assert foreground.get_foreground_process_name() is None


def test_window_closed_before_pid_lookup(windows):
    # Windows 11 returns thread id 0 and an arbitrary pid for a window that is gone.
    windows(thread_pid=(0, -1535393248))
    assert foreground.get_foreground_process_name() is None


@pytest.mark.parametrize("error", [psutil.NoSuchProcess, psutil.AccessDenied])
def test_unreadable_process_is_logged_at_debug_level(windows, caplog, error):
    def fail(pid):
        raise error(pid)

    windows(process=fail)
    with caplog.at_level(logging.DEBUG):
        assert foreground.get_foreground_process_name() is None
    assert [record.levelno for record in caplog.records] == [logging.DEBUG]


FRAME_HOST = "ApplicationFrameHost.exe"
TOP, HOST_PID, APP_PID = 10, 30, 40


@pytest.fixture
def uwp(monkeypatch):
    """Fake a frame host window. Children are (thread id, pid) pairs.

    Returns the list of child windows that were visited.
    """

    def _set(children, app="CalculatorApp.exe", host=FRAME_HOST):
        windows = {TOP: (20, HOST_PID)} | {100 + i: ids for i, ids in enumerate(children)}
        visited = []

        def enum_children(hwnd, callback, extra):
            assert hwnd == TOP
            for child in list(windows)[1:]:
                visited.append(child)
                if not callback(child, extra):
                    break

        class Process:
            def __init__(self, pid):
                self.pid = pid

            def name(self):
                if self.pid == HOST_PID:
                    return host
                assert self.pid == APP_PID
                if isinstance(app, str):
                    return app
                raise app(self.pid)

        monkeypatch.setattr(foreground.win32gui, "GetForegroundWindow", lambda: TOP)
        monkeypatch.setattr(foreground.win32gui, "EnumChildWindows", enum_children)
        monkeypatch.setattr(
            foreground.win32process, "GetWindowThreadProcessId", windows.__getitem__
        )
        monkeypatch.setattr(foreground.psutil, "Process", Process)
        return visited

    return _set


@pytest.mark.parametrize("host", [FRAME_HOST, FRAME_HOST.lower()])
def test_uwp_returns_first_child_with_another_pid(uwp, host):
    visited = uwp([(20, HOST_PID), (21, APP_PID), (22, 50)], host=host)
    assert foreground.get_foreground_process_name() == "CalculatorApp.exe"
    assert visited == [100, 101]  # Stops at the match.


@pytest.mark.parametrize(
    "children",
    [
        [],
        [(20, HOST_PID), (20, HOST_PID)],
        [(0, -1535393248)],  # The child window closed during the search.
    ],
)
def test_uwp_without_app_window_falls_back(uwp, caplog, children):
    uwp(children)
    with caplog.at_level(logging.DEBUG):
        assert foreground.get_foreground_process_name() == FRAME_HOST
    assert [record.levelno for record in caplog.records] == [logging.DEBUG]


@pytest.mark.parametrize("error", [psutil.NoSuchProcess, psutil.AccessDenied])
def test_uwp_with_unreadable_app_falls_back(uwp, caplog, error):
    uwp([(21, APP_PID)], app=error)
    with caplog.at_level(logging.DEBUG):
        assert foreground.get_foreground_process_name() == FRAME_HOST
    assert {record.levelno for record in caplog.records} == {logging.DEBUG}


def test_normal_application_does_not_search_child_windows(windows, monkeypatch):
    windows(process=FakeProcess)
    monkeypatch.setattr(
        foreground.win32gui,
        "EnumChildWindows",
        lambda *args: pytest.fail("child windows were searched"),
    )
    assert foreground.get_foreground_process_name() == "chrome.exe"


def test_missing_window_is_logged_only_when_the_state_changes(windows, caplog, monkeypatch):
    monkeypatch.setattr(foreground, "_window_missing", False)
    caplog.set_level(logging.DEBUG)
    for hwnd in (0, 0, 0, 10, 10, 0, 0):
        windows(hwnd=hwnd, process=FakeProcess)
        foreground.get_foreground_process_name()
    assert caplog.text.count("No foreground window") == 2
