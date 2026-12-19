import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.tracker import instance
from app.tracker.instance import Instance, StopResult, StopSignal

PROJECT = Path(__file__).resolve().parent.parent
HOLDER = """
import sys
from app.tracker import instance
instance.MUTEX_NAME = sys.argv[1]
held = instance.Instance.acquire()
print("held" if held else "busy", flush=True)
sys.stdin.read()
"""


@pytest.fixture
def other_process(instance_names):
    """Start processes that try to become the running tracker. They end with the test."""
    processes = []

    def _start():
        process = subprocess.Popen(
            [sys.executable, "-c", HOLDER, instance_names[0]],
            cwd=PROJECT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        processes.append(process)
        return process, process.stdout.readline().strip()

    yield _start
    for process in processes:
        process.kill()
        process.communicate()


def test_second_process_is_refused_until_the_first_ends(other_process):
    with Instance.acquire():
        assert instance.is_running()
        assert other_process()[1] == "busy"
    assert not instance.is_running()
    assert other_process()[1] == "held"
    assert instance.is_running()
    assert Instance.acquire() is None


def test_killed_tracker_does_not_block_the_next_one(other_process):
    process, state = other_process()
    assert state == "held"
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    process.wait(5)
    deadline = time.monotonic() + 5
    while instance.is_running() and time.monotonic() < deadline:
        time.sleep(0.05)
    with Instance.acquire() as held:
        assert held


def test_status_query_does_not_block_a_starting_tracker(other_process):
    """Another process that only looks at the mutex does not own it."""
    handle = instance.win32event.CreateMutex(None, False, instance.MUTEX_NAME)
    try:
        assert other_process()[1] == "held"
    finally:
        handle.Close()


def test_request_stop_without_a_tracker():
    assert instance.request_stop(timeout=1) is StopResult.NOT_RUNNING


def test_request_stop_waits_until_the_signal_is_released():
    signal = StopSignal()
    assert not signal.is_set()
    ended = []

    def tracker():
        assert signal.wait(5)
        time.sleep(0.3)
        ended.append(True)
        signal.close()

    thread = threading.Thread(target=tracker)
    thread.start()
    assert instance.request_stop(timeout=5) is StopResult.STOPPED
    assert ended
    thread.join()


def test_request_stop_reports_a_tracker_that_does_not_stop():
    with StopSignal():
        assert instance.request_stop(timeout=0.2) is StopResult.TIMED_OUT


def test_signal_of_a_stopped_tracker_does_not_stop_the_next_one():
    with StopSignal():
        instance.request_stop(timeout=0)
    with StopSignal() as signal:
        assert not signal.is_set()


def test_supervised_means_that_something_waits_for_the_signal():
    assert not instance.is_stop_signal_present()
    with StopSignal():
        assert instance.is_stop_signal_present()
        assert not instance.is_running()
