from datetime import timedelta

from app.utils.time_utils import utc_now


def test_utc_now_is_aware_utc():
    assert utc_now().utcoffset() == timedelta(0)
