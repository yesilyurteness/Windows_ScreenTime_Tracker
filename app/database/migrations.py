"""Schema creation, version check and migration."""

import sqlite3
from contextlib import closing
from pathlib import Path

from sqlalchemy import Connection, Engine, text

from app.database.models import metadata
from app.utils.time_utils import utc_now

SCHEMA_VERSION = 3
# The dashboard can still read this version. It lacks only the site column.
OLDEST_READABLE_VERSION = 2


class SchemaError(Exception):
    """The database is newer than this version of the application or cannot be migrated."""


def migrate(engine: Engine) -> None:
    """Bring the database to the current schema. Does not write to an up-to-date one."""
    with engine.connect() as connection:
        if _read_version(connection) == SCHEMA_VERSION:
            return
    with engine.connect() as connection:
        # Python's sqlite3 starts no transaction for schema changes, so each one would be
        # committed on its own. The lock also keeps a second process from migrating.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        version = _read_version(connection)
        if version == 1:
            _back_up(engine, f"{engine.url.database}.v1-{utc_now():%Y%m%dT%H%M%S%fZ}.bak")
            _migrate_v1(connection)
        elif version == 2:
            _back_up(engine, str(v2_backup_path(Path(engine.url.database))))
            _migrate_v2(connection)
        else:
            metadata.create_all(connection)
        connection.execute(text(f"PRAGMA user_version = {SCHEMA_VERSION}"))
        connection.commit()


def _read_version(connection: Connection) -> int:
    version = connection.execute(text("PRAGMA user_version")).scalar_one()
    if version > SCHEMA_VERSION:
        raise SchemaError(
            f"Database schema version {version} is newer than supported ({SCHEMA_VERSION})"
        )
    return version


def v2_backup_path(database: Path) -> Path:
    """screen_time.v2-backup.db next to the database. An existing one is never replaced."""
    target = database.with_name(f"{database.stem}.v2-backup.db")
    if target.exists():
        target = database.with_name(f"{database.stem}.v2-backup-{utc_now():%Y%m%dT%H%M%S%fZ}.db")
    return target


def _back_up(engine: Engine, target: str) -> None:
    """Copy the database next to itself.

    SQLite's backup also includes committed data that is still in the WAL file, which a
    copy of the main file would miss.
    """
    path = engine.url.database
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(target)) as backup:
        source.backup(backup)


def _migrate_v2(connection: Connection) -> None:
    """Add the site of browser intervals. Older rows keep NULL."""
    connection.execute(text("ALTER TABLE usage_intervals ADD COLUMN site VARCHAR"))


def _migrate_v1(connection: Connection) -> None:
    """Allow locked intervals and add system events.

    SQLite cannot change a check constraint, so the table is created again and filled.
    """
    connection.execute(text("ALTER TABLE usage_intervals RENAME TO usage_intervals_v1"))
    # Index names are unique in the whole database.
    connection.execute(text("DROP INDEX ix_usage_intervals_end_time_utc"))
    metadata.create_all(connection)
    columns = (
        "id, process_name, activity_type, start_time_utc, end_time_utc, duration_seconds, "
        "status, created_at_utc"
    )
    connection.execute(
        text(f"INSERT INTO usage_intervals ({columns}) SELECT {columns} FROM usage_intervals_v1")
    )
    _check_row_count(
        connection.execute(text("SELECT count(*) FROM usage_intervals_v1")).scalar_one(),
        connection.execute(text("SELECT count(*) FROM usage_intervals")).scalar_one(),
    )
    connection.execute(text("DROP TABLE usage_intervals_v1"))


def _check_row_count(before: int, after: int) -> None:
    if before != after:
        raise SchemaError(f"Migration stopped: {before} rows before, {after} rows after")
