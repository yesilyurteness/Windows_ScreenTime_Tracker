from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.utils.time_utils import local_day_bounds, utc_now


def test_utc_now_is_aware_utc():
    assert utc_now().utcoffset() == timedelta(0)


def test_day_bounds_are_local_midnights_in_utc():
    start, end = local_day_bounds(date(2026, 1, 5), timezone(timedelta(hours=3)))
    assert start == datetime(2026, 1, 4, 21, tzinfo=timezone.utc)
    assert end == datetime(2026, 1, 5, 21, tzinfo=timezone.utc)
    assert start.utcoffset() == end.utcoffset() == timedelta(0)


def test_day_bounds_default_to_the_system_time_zone():
    start, end = local_day_bounds(date(2026, 1, 5))
    assert start.astimezone().replace(tzinfo=None) == datetime.combine(date(2026, 1, 5), time.min)
    assert end.astimezone().replace(tzinfo=None) == datetime.combine(date(2026, 1, 6), time.min)


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25), (date(2026, 6, 1), 24)],
)
def test_day_length_follows_daylight_saving_time(day, hours):
    start, end = local_day_bounds(day, ZoneInfo("Europe/Berlin"))
    assert end - start == timedelta(hours=hours)
