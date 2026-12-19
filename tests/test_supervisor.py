import os
import subprocess
import sys

import pytest

from app.tracker import supervisor


class FakeStop:
    """Records the pauses. stop_at is the number of the pause in which --stop arrives."""

    def __init__(self, stop_at=None):
        self.pauses, self.stop_at = [], stop_at

    def is_set(self):
        return False

    def wait(self, seconds):
        self.pauses.append(seconds)
        return len(self.pauses) == self.stop_at


@pytest.fixture
def trackers(monkeypatch):
    """Play (exit code, run time) pairs instead of starting processes."""

    def _set(*runs):
        runs, clock, started = iter(runs), [0.0], []

        class FakeProcess:
            def __init__(self, command, env):
                self.code, seconds = next(runs)
                if isinstance(self.code, Exception):
                    raise self.code
                started.append(command)
                clock[0] += seconds

            def wait(self):
                return self.code

        monkeypatch.setattr(supervisor.subprocess, "Popen", FakeProcess)
        monkeypatch.setattr(supervisor.time, "monotonic", lambda: clock[0])
        return started

    return _set


def test_normal_end_is_final(trackers):
    started, stop = trackers((0, 100)), FakeStop()
    assert supervisor.run_supervisor(["tracker"], stop) == 0
    assert len(started) == 1 and stop.pauses == []


def test_crash_and_kill_restart_the_tracker(trackers, caplog):
    started, stop = trackers((1, 0), (0xFFFFFFFF, 0), (0, 0)), FakeStop()
    assert supervisor.run_supervisor(["tracker"], stop) == 0
    assert len(started) == 3 and stop.pauses == [5, 10]
    assert "exit code 1" in caplog.text


def test_pause_grows_to_a_limit_and_is_reset_after_a_long_run(trackers):
    runs = [(1, 0)] * 8 + [(1, supervisor.STABLE_SECONDS), (0, 0)]
    stop = FakeStop()
    trackers(*runs)
    supervisor.run_supervisor(["tracker"], stop)
    assert stop.pauses == [5, 10, 20, 40, 80, 160, 300, 300, 5]


def test_stop_during_the_pause_prevents_the_restart(trackers):
    started = trackers((1, 0), (0, 0))
    assert supervisor.run_supervisor(["tracker"], FakeStop(stop_at=1)) == 0
    assert len(started) == 1


def test_tracker_that_cannot_start_is_tried_again(trackers, caplog):
    started, stop = trackers((FileNotFoundError(2, "gone"), 0), (0, 0)), FakeStop()
    assert supervisor.run_supervisor(["tracker"], stop) == 0
    assert len(started) == 1 and stop.pauses == [5]
    assert "cannot be started" in caplog.text


def test_ctrl_c_waits_for_the_tracker(monkeypatch):
    class Interrupted:
        calls = 0

        def __init__(self, command, env):
            pass

        def wait(self):
            Interrupted.calls += 1
            if Interrupted.calls == 1:
                raise KeyboardInterrupt
            return 0

    monkeypatch.setattr(supervisor.subprocess, "Popen", Interrupted)
    assert supervisor.run_supervisor(["tracker"], FakeStop()) == 0
    assert Interrupted.calls == 2


def test_tracker_runs_in_the_venv_without_the_venv_launcher():
    """Windows ends the launcher first at shutdown, and the tracker would end with it."""
    code = "import os, sys, sqlalchemy, win32gui; print(os.getppid(), sys.prefix)"
    output = subprocess.run(
        [supervisor.tracker_interpreter(), "-c", code],
        env=supervisor.tracker_environment(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split(maxsplit=1)
    assert int(output[0]) == os.getpid()
    assert output[1].strip() == sys.prefix
