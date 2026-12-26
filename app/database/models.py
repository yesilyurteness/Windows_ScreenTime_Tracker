"""SQLAlchemy table definitions."""

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    Dialect,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    TypeDecorator,
    UniqueConstraint,
)

from app.utils.time_utils import utc_now


class UtcDateTime(TypeDecorator):
    """Stores aware datetimes as ISO 8601 UTC text: 2026-01-05T09:00:00.000000+00:00.

    SQLite has no datetime type, and SQLAlchemy's DateTime silently drops the UTC offset
    there. Every value is converted to UTC and written with the same width, so the text
    order is the time order and range queries can use an index.
    """

    impl = String
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("datetime has no time zone")
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")

    def process_result_value(self, value: str | None, dialect: Dialect) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)


metadata = MetaData()

# Intervals never overlap, so the start identifies an interval and cannot repeat.
usage_intervals = Table(
    "usage_intervals",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("process_name", String),
    Column("activity_type", String, nullable=False),
    Column("start_time_utc", UtcDateTime, nullable=False, unique=True),
    Column("end_time_utc", UtcDateTime, nullable=False, index=True),
    Column("duration_seconds", Float, nullable=False),
    Column("status", String, nullable=False),
    Column("created_at_utc", UtcDateTime, nullable=False, default=utc_now),
    # Added in schema version 3. Older rows have none.
    Column("site", String),
    CheckConstraint("activity_type IN ('active', 'idle', 'passive', 'locked')"),
    CheckConstraint("status IN ('open', 'closed', 'estimated')"),
    CheckConstraint("process_name IS NOT NULL OR activity_type IN ('passive', 'locked')"),
    CheckConstraint("end_time_utc >= start_time_utc"),
)

# One notification is one row. The same fact reported by two sources is kept twice.
# event_type has no check, so that new types do not require rebuilding the table.
system_events = Table(
    "system_events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("event_type", String, nullable=False),
    Column("event_time_utc", UtcDateTime, nullable=False),
    Column("source", String, nullable=False),
    Column("description", String),
    Column("raw_event_id", String),
    UniqueConstraint("event_type", "event_time_utc", "source"),
)
