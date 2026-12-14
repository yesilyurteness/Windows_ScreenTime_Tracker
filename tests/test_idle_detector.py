import pytest

from app.tracker import idle_detector


@pytest.mark.parametrize(
    ("now", "last", "seconds"),
    [
        (5_000, 3_500, 1.5),
        (3_500, 3_500, 0),
        (500, 0xFFFFFFFF - 499, 1.0),  # The counter wrapped between the two readings.
        (500, -500, 1.0),  # The same tick value read as a signed integer.
    ],
)
def test_idle_seconds_from_ticks(now, last, seconds):
    assert idle_detector.idle_seconds_from_ticks(now, last) == seconds


def test_last_input_is_read_before_the_current_tick(monkeypatch):
    calls = []

    def fake(name, value):
        return lambda: calls.append(name) or value

    monkeypatch.setattr(idle_detector.win32api, "GetLastInputInfo", fake("last", 1_000))
    monkeypatch.setattr(idle_detector.win32api, "GetTickCount", fake("now", 3_000))
    assert idle_detector.get_idle_seconds() == 2.0
    assert calls == ["last", "now"]
