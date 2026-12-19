import logging
import sys

import pytest

from app.utils import logger as logger_module
from app.utils.logger import LOG_FILE_NAME, mask_profile_path, setup_logging


@pytest.fixture(autouse=True)
def restore_root_logger():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers[:] = []  # setup_logging closes the handlers it replaces.
    yield
    for handler in root.handlers:
        handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.parametrize("verbose", [False, True])
def test_debug_lines_reach_only_the_verbose_console(tmp_path, capsys, verbose):
    setup_logging(tmp_path, verbose)
    logging.getLogger("test").debug("usage line")
    logging.getLogger("test").info("status line")

    file_text = (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "status line" in file_text and "usage line" not in file_text
    console = capsys.readouterr().err
    assert "status line" in console
    assert ("usage line" in console) is verbose


def test_verbose_hides_debug_lines_of_comtypes(tmp_path, capsys):
    setup_logging(tmp_path, verbose=True)
    logging.getLogger("comtypes.client").debug("released pointer")
    logging.getLogger("app.tracker").debug("closed interval")
    output = capsys.readouterr().err
    assert "closed interval" in output
    assert "released pointer" not in output


def test_without_a_console_only_the_file_is_used(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)
    setup_logging(tmp_path, verbose=True)
    assert len(logging.getLogger().handlers) == 1
    logging.getLogger("test").info("status line")
    assert "status line" in (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8")


def test_log_rotates_and_keeps_three_old_files(tmp_path, monkeypatch):
    monkeypatch.setattr(logger_module, "MAX_BYTES", 500)
    setup_logging(tmp_path)
    for number in range(100):
        logging.getLogger("test").info("line %d", number)
    files = sorted(file.name for file in tmp_path.iterdir())
    assert files == [LOG_FILE_NAME, *(f"{LOG_FILE_NAME}.{n}" for n in (1, 2, 3))]
    assert all(file.stat().st_size <= 500 for file in tmp_path.iterdir())
    assert "line 99" in (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8")


@pytest.fixture
def profile(monkeypatch):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\some.one")


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        (r"C:\Users\some.one\x.py", r"%USERPROFILE%\x.py"),
        (r"c:\users\SOME.ONE\x.py", r"%USERPROFILE%\x.py"),
        ("C:/Users/some.one/x.py", "%USERPROFILE%/x.py"),
        (r"'C:\\Users\\some.one\\x.py'", r"'%USERPROFILE%\\x.py'"),
        (r"home is C:\Users\some.one", "home is %USERPROFILE%"),
        (r"C:\Users\some.one2\x.py", r"C:\Users\some.one2\x.py"),
        (r"C:\Users\someXone\x.py", r"C:\Users\someXone\x.py"),
    ],
)
def test_profile_path_is_masked(profile, text, masked):
    assert mask_profile_path(text) == masked


def test_unknown_profile_does_not_prevent_logging(monkeypatch):
    for name in ("USERPROFILE", "HOMEPATH", "HOMEDRIVE"):
        monkeypatch.delenv(name, raising=False)
    assert mask_profile_path(r"C:\Users\x ~ text") == r"C:\Users\x ~ text"


def test_messages_and_tracebacks_are_masked(profile, tmp_path, capsys):
    setup_logging(tmp_path)
    try:
        raise OSError(2, "not found", r"C:\Users\some.one\secret.db")
    except OSError:
        logging.getLogger("test").exception("failed in %s", r"C:\Users\some.one")
    for text in (
        (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8"),
        capsys.readouterr().err,
    ):
        assert "Traceback" in text and "%USERPROFILE%" in text
        assert "some.one" not in text
