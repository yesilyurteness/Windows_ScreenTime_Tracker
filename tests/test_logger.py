import logging

import pytest

from app.utils.logger import LOG_FILE_NAME, setup_logging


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
