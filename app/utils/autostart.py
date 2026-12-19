"""Reads the Task Scheduler task that scripts/install_autostart.ps1 creates."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

import win32com.client

TASK_NAME = "ScreenTimeTracker"  # The scripts use the same name.
_INCLUDE_HIDDEN = 1


@dataclass(frozen=True)
class AutostartTask:
    enabled: bool
    missing: list[Path]  # Files that the task needs but that do not exist.


def read_task() -> AutostartTask | None:
    """None if the task is not installed. Raises if the Task Scheduler cannot be read."""
    for task in _root_tasks():
        if task.Name == TASK_NAME:
            action = task.Definition.Actions.Item(1)
            files = _needed_files(action.Path, action.Arguments)
            return AutostartTask(bool(task.Enabled), [f for f in files if not f.is_file()])
    return None


def _root_tasks() -> list:
    service = win32com.client.Dispatch("Schedule.Service")
    service.Connect()
    return list(service.GetFolder("\\").GetTasks(_INCLUDE_HIDDEN))


def _needed_files(program: str, arguments: str) -> list[Path]:
    interpreter = Path(os.path.expandvars(program.strip('"')))
    files = [interpreter]
    script = re.match(r'"([^"]+)"', arguments or "")
    if script:
        files.append(Path(script[1]))
    # The program in .venv only works while the Python installation it was made from exists.
    home = _python_home(interpreter.parent.parent / "pyvenv.cfg")
    if home:
        files.append(home / interpreter.name)
    return files


def _python_home(config: Path) -> Path | None:
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == "home":
            return Path(value.strip())
    return None
