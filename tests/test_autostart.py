from types import SimpleNamespace

import pytest

from app.utils import autostart


@pytest.fixture
def tasks(monkeypatch):
    """Fake the Task Scheduler with (name, enabled, program, arguments) tasks."""

    def _set(*tasks):
        def fake(name, enabled, program, arguments):
            action = SimpleNamespace(Path=program, Arguments=arguments)
            actions = SimpleNamespace(Count=1, Item=lambda number: action)
            definition = SimpleNamespace(Actions=actions)
            return SimpleNamespace(Name=name, Enabled=enabled, Definition=definition)

        found = [fake(*task) for task in tasks]
        monkeypatch.setattr(autostart, "_root_tasks", lambda: found)

    return _set


@pytest.fixture
def project(tmp_path):
    """A project with .venv, and the Python installation that the .venv refers to."""
    scripts, python = tmp_path / "project dir" / ".venv" / "Scripts", tmp_path / "python"
    scripts.mkdir(parents=True)
    python.mkdir()
    for file in (scripts / "pythonw.exe", python / "pythonw.exe", scripts.parents[1] / "run.py"):
        file.touch()
    (scripts.parent / "pyvenv.cfg").write_text(f"home = {python}\nversion = 3.14\n")
    return SimpleNamespace(
        program=scripts / "pythonw.exe", script=scripts.parents[1] / "run.py", python=python
    )


def add(tasks, project, enabled=True):
    tasks(
        ("Other", True, "x.exe", ""),
        (autostart.TASK_NAME, enabled, str(project.program), f'"{project.script}" --supervise'),
    )


def test_no_task(tasks):
    tasks(("Other", True, "x.exe", ""))
    assert autostart.read_task() is None


@pytest.mark.parametrize("enabled", [True, False])
def test_complete_task(tasks, project, enabled):
    add(tasks, project, enabled)
    task = autostart.read_task()
    assert (task.enabled, task.missing) == (enabled, [])


@pytest.mark.parametrize("name", ["program", "script"])
def test_moved_project_is_found(tasks, project, name):
    add(tasks, project)
    path = getattr(project, name)
    path.unlink()
    assert path in autostart.read_task().missing


def test_removed_python_installation_is_found(tasks, project):
    add(tasks, project)
    (project.python / "pythonw.exe").unlink()
    assert autostart.read_task().missing == [project.python / "pythonw.exe"]


def test_environment_variables_in_the_program_are_expanded(tasks, project, monkeypatch):
    monkeypatch.setenv("STT_TEST", str(project.program.parent))
    tasks((autostart.TASK_NAME, True, r"%STT_TEST%\pythonw.exe", f'"{project.script}"'))
    assert autostart.read_task().missing == []


def test_real_task_scheduler_can_be_read():
    assert len(autostart._root_tasks()) > 0
