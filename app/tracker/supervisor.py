"""Starts the tracker and starts it again after a crash.

Task Scheduler cannot do this. Measured on Windows 11, its "restart on failure" setting only
reacts to a program that cannot be started, not to an exit code or a killed process.
"""

import logging
import os
import subprocess
import sys
import time

from app.tracker.instance import StopSignal

FIRST_PAUSE_SECONDS = 5
MAX_PAUSE_SECONDS = 300
# After a run of this length, the next crash counts as a new problem.
STABLE_SECONDS = 600

logger = logging.getLogger(__name__)


def tracker_interpreter() -> str:
    """The real Python interpreter, not the launcher with the same name in .venv.

    The launcher starts the interpreter as a second process and takes it down when it ends.
    In every measured logoff, restart and shutdown, a tracker behind the windowless launcher
    was ended before it could save the open interval. Without the launcher it always could.
    """
    return sys._base_executable


def tracker_environment() -> dict[str, str]:
    """Makes the real interpreter use .venv, in the same way as multiprocessing does."""
    return {**os.environ, "__PYVENV_LAUNCHER__": sys.executable}


def run_supervisor(command: list[str], stop: StopSignal) -> int:
    """Run the command until it returns 0 or --stop arrives. Returns the exit code.

    The tracker returns 0 after --stop, Ctrl+C and the end of the Windows session, and if
    another tracker is already running.
    """
    pause = FIRST_PAUSE_SECONDS
    while True:
        started = time.monotonic()
        try:
            code = _run(command)
        except OSError as error:
            logger.error("The tracker cannot be started: %s", error.strerror)
        else:
            if code == 0:
                logger.info("Tracker ended normally")
                return 0
            logger.warning("Tracker ended unexpectedly with exit code %s", code)
        if time.monotonic() - started >= STABLE_SECONDS:
            pause = FIRST_PAUSE_SECONDS
        logger.info("Next start in %d seconds", pause)
        if stop.wait(pause):
            logger.info("Supervisor stopped by --stop")
            return 0
        pause = min(pause * 2, MAX_PAUSE_SECONDS)


def _run(command: list[str]) -> int:
    process = subprocess.Popen(command, env=tracker_environment())
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            pass  # In a console, the tracker receives Ctrl+C as well and ends by itself.
