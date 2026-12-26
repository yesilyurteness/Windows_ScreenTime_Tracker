"""SQLite connection setup."""

import sqlite3
from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.database.migrations import OLDEST_READABLE_VERSION, SCHEMA_VERSION, SchemaError, migrate

DB_FILE_NAME = "screen_time.db"
BUSY_TIMEOUT_MS = 5000

# What open_database and later queries can raise.
DATABASE_ERRORS = (OSError, sqlite3.Error, SQLAlchemyError, SchemaError)


def open_database(data_dir: Path) -> Engine:
    """Open the database, creating the folder, file and schema if they do not exist."""
    data_dir.mkdir(parents=True, exist_ok=True)
    # Error messages must not carry process names into the log, so parameters are hidden.
    url = URL.create("sqlite", database=str(data_dir / DB_FILE_NAME))
    engine = create_engine(url, hide_parameters=True)
    event.listen(engine, "connect", _set_pragmas)
    migrate(engine)
    return engine


def open_readonly(data_dir: Path) -> Engine:
    """Open an existing database for the dashboard. SQLite refuses every write.

    An older database is not migrated here. The next start of the tracker does that. Until
    then, version 2 is read as it is: its intervals have no site.
    """
    uri = (data_dir / DB_FILE_NAME).absolute().as_uri() + "?mode=ro"

    def connect() -> sqlite3.Connection:
        connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
        connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        return connection

    engine = create_engine("sqlite://", creator=connect, poolclass=NullPool, hide_parameters=True)
    with engine.connect() as connection:
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
    if not OLDEST_READABLE_VERSION <= version <= SCHEMA_VERSION:
        raise SchemaError(
            f"Database schema version {version} does not match this version of the application "
            f"({SCHEMA_VERSION}). Start the tracker once to update an older database"
        )
    return engine


def readonly_schema_version(data_dir: Path) -> int | None:
    """The schema version of an existing database, or None if there is no database yet."""
    path = data_dir / DB_FILE_NAME
    if not path.exists():
        return None
    engine = open_readonly(data_dir)
    try:
        with engine.connect() as connection:
            return connection.exec_driver_sql("PRAGMA user_version").scalar_one()
    finally:
        engine.dispose()


def database_error_text(error: Exception) -> str:
    """Error message without file paths, which contain the Windows user name."""
    if isinstance(error, OSError):
        return error.strerror or type(error).__name__
    return str(error)


def _set_pragmas(connection: sqlite3.Connection, _: object) -> None:
    # The timeout comes first so that it also covers the switch to WAL.
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
