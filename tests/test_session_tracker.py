import logging

import pytest

from app.tracker import session_tracker
from app.tracker.session_tracker import is_session_locked


@pytest.mark.parametrize(("flags", "locked"), [(0, True), (1, False), (-1, None)])
def test_session_flags(monkeypatch, flags, locked):
    monkeypatch.setattr(session_tracker, "_read_session_flags", lambda: flags)
    assert is_session_locked() is locked


def test_failed_query_is_unknown(monkeypatch, caplog):
    def fail():
        raise OSError("not available")

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(session_tracker, "_read_session_flags", fail)
    assert is_session_locked() is None
    (record,) = caplog.records
    assert record.levelno == logging.DEBUG


def test_real_query():
    assert session_tracker._read_session_flags() in (0, 1, -1)
