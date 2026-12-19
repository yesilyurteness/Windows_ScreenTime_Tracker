import subprocess
import sys
from pathlib import Path

from app.utils import environment

PROJECT = Path(__file__).resolve().parent.parent


def test_project_environment_is_accepted():
    assert environment.find_problems(PROJECT) == []


def test_other_environment_is_named(tmp_path):
    (problem,) = environment.find_problems(tmp_path)
    assert str(tmp_path / ".venv") in problem and sys.prefix in problem


def test_missing_package_is_named(monkeypatch):
    monkeypatch.setattr(environment, "REQUIRED_MODULES", ("json", "no_such_module_xyz"))
    (problem,) = environment.find_problems(PROJECT)
    assert "no_such_module_xyz" in problem


def test_broken_package_is_named(monkeypatch, tmp_path):
    (tmp_path / "broken_xyz.py").write_text("raise OSError('dll missing')")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(environment, "REQUIRED_MODULES", ("broken_xyz",))
    (problem,) = environment.find_problems(PROJECT)
    assert "broken_xyz" in problem and "OSError" in problem


def test_every_third_party_import_of_the_tracker_is_checked():
    """A package that run.py needs but the check does not know would go unnoticed."""
    code = (
        "import sys; before = set(sys.modules); import run; "
        "print(*{n.partition('.')[0] for n in set(sys.modules) - before "
        "if 'site-packages' in (getattr(sys.modules[n], '__file__', None) or '')})"
    )
    output = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT, capture_output=True, text=True, check=True
    ).stdout
    checked = {name.partition(".")[0] for name in environment.REQUIRED_MODULES}
    used_directly = {
        "comtypes", "psutil", "pycaw", "sqlalchemy", "yaml",
        "win32api", "win32event", "win32evtlog", "win32gui", "win32process", "win32ts",
    }
    assert used_directly & set(output.split()) <= checked


def run_with_base_interpreter(tmp_path, *arguments):
    """Run run.py outside .venv and without any packages, with its own log folder."""
    env = {"LOCALAPPDATA": str(tmp_path), "SYSTEMROOT": r"C:\Windows"}
    result = subprocess.run(
        [sys._base_executable, "-E", "-S", str(PROJECT / "run.py"), *arguments],
        env=env, capture_output=True, text=True, timeout=60,
    )
    logs = list((tmp_path / "ScreenTimeTracker" / "logs").glob("*.log"))
    return result, "".join(log.read_text(encoding="utf-8") for log in logs)


def test_wrong_interpreter_is_logged_and_ends_with_an_error(tmp_path):
    for arguments in ([], ["--supervise"]):
        result, log = run_with_base_interpreter(tmp_path, *arguments)
        assert result.returncode != 0
        assert ".venv" in log and "sqlalchemy" in log
        assert ".venv" in result.stderr
