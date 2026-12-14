"""Time helpers."""

from datetime import date, datetime, time, timedelta, timezone, tzinfo


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_day_bounds(day: date, tz: tzinfo | None = None) -> tuple[datetime, datetime]:
    """Start of the day and of the next day in UTC. Without tz, the system time zone is used.

    Both midnights are converted separately, so days with a clock change have 23 or 25 hours.
    """

    def midnight(local_day: date) -> datetime:
        return datetime.combine(local_day, time.min, tzinfo=tz).astimezone(timezone.utc)

    return midnight(day), midnight(day + timedelta(days=1))
