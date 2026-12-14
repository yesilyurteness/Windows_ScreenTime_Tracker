"""SQLite connection setup."""

import sqlite3
from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.exc import SQLAlchemyError

from app.database.migrations import SchemaError, migrate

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
