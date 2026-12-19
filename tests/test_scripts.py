import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from app.utils.autostart import TASK_NAME

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
ICON = SCRIPTS.parent / "app" / "dashboard" / "static" / "screen_time.ico"
PARAMETERS = {
    "install_autostart.ps1": ["StartNow"],
    "uninstall_autostart.ps1": [],
    "start_tracker.ps1": [],
    "stop_tracker.ps1": [],
    "start_dashboard.ps1": [],
    "install_dashboard_shortcut.ps1": ["Folder"],
    "uninstall_dashboard_shortcut.ps1": ["Folder"],
}
PARSE = """
$errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$null, [ref]$errors)
$names = @($ast.ParamBlock.Parameters | Where-Object {{ $_ }} | ForEach-Object {{ $_.Name.VariablePath.UserPath }})
$commands = @($ast.FindAll({{ $args[0] -is [Management.Automation.Language.CommandAst] }}, $true) |
    ForEach-Object {{ $_.GetCommandName() }})
ConvertTo-Json @{{ errors = @($errors).Count; names = $names; commands = $commands }}
"""


def powershell(*arguments):
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", *arguments],
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture(scope="module")
def parsed():
    return {
        name: json.loads(powershell("-Command", PARSE.format(path=SCRIPTS / name)).stdout)
        for name in PARAMETERS
    }


@pytest.mark.parametrize("name", PARAMETERS)
def test_script_parses_and_has_the_documented_parameters(parsed, name):
    assert parsed[name]["errors"] == 0
    assert parsed[name]["names"] == PARAMETERS[name]


@pytest.mark.parametrize("name", PARAMETERS)
def test_script_is_ascii(name):
    """Windows PowerShell 5.1 reads files without a byte order mark in the ANSI code page."""
    assert (SCRIPTS / name).read_bytes().isascii()


def test_scripts_never_end_the_task_by_force(parsed):
    """That would end the supervisor and leave the tracker running without it."""
    for name in PARAMETERS:
        assert not {"Stop-ScheduledTask", "Stop-Process"} & set(parsed[name]["commands"])


def test_task_scripts_use_the_name_that_status_looks_for():
    for name in ("install_autostart.ps1", "uninstall_autostart.ps1", "start_tracker.ps1"):
        assert f"$taskName = '{TASK_NAME}'" in (SCRIPTS / name).read_text()


@pytest.mark.parametrize(
    "name",
    [
        "install_autostart.ps1",
        "stop_tracker.ps1",
        "start_dashboard.ps1",
        "install_dashboard_shortcut.ps1",
    ],
)
def test_missing_venv_is_explained(tmp_path, name):
    """The scripts find the project from their own location."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPTS / name, tmp_path / "scripts")
    result = powershell("-File", str(tmp_path / "scripts" / name))
    assert result.returncode != 0
    assert ".venv" in result.stdout + result.stderr


def icon_sizes(path):
    """From the directory of the file. A width or height of 0 means 256."""
    content = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", content)
    assert (reserved, kind) == (0, 1)
    entries = [struct.unpack_from("<BB", content, 6 + 16 * index) for index in range(count)]
    return sorted((width or 256, height or 256) for width, height in entries)


def test_icon_contains_all_sizes(tmp_path):
    expected = [(size, size) for size in (16, 24, 32, 48, 64, 128, 256)]
    assert icon_sizes(ICON) == expected
    built = tmp_path / "built.ico"
    subprocess.run([sys.executable, str(SCRIPTS / "build_icon.py"), str(built)], check=True)
    assert built.read_bytes() == ICON.read_bytes()  # The file belongs to the script.


READ_SHORTCUT = """
$link = (New-Object -ComObject WScript.Shell).CreateShortcut('{path}')
ConvertTo-Json @{{ target = $link.TargetPath; arguments = $link.Arguments; icon = $link.IconLocation; folder = $link.WorkingDirectory }}
"""


def test_shortcut_is_created_and_removed(tmp_path):
    """In a temporary folder. The desktop is never touched by the tests."""
    link = tmp_path / "Screen Time.lnk"
    for _ in range(2):  # The second run updates the shortcut.
        install = SCRIPTS / "install_dashboard_shortcut.ps1"
        assert powershell("-File", str(install), "-Folder", str(tmp_path)).returncode == 0
    shortcut = json.loads(powershell("-Command", READ_SHORTCUT.format(path=link)).stdout)
    project = SCRIPTS.parent
    assert Path(shortcut["target"]) == project / ".venv" / "Scripts" / "pythonw.exe"
    assert shortcut["arguments"] == f'"{project / "run.py"}" --dashboard'
    assert Path(shortcut["folder"]) == project
    icon, index = shortcut["icon"].rsplit(",", 1)
    assert Path(icon) == ICON and index.strip() == "0"

    for expected in ("Shortcut removed", "not installed"):
        uninstall = SCRIPTS / "uninstall_dashboard_shortcut.ps1"
        result = powershell("-File", str(uninstall), "-Folder", str(tmp_path))
        assert result.returncode == 0 and expected in result.stdout
    assert not link.exists()
