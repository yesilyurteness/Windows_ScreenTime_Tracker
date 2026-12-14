"""Schema creation and version check."""

from sqlalchemy import Engine, text

from app.database.models import metadata

SCHEMA_VERSION = 1


class SchemaError(Exception):
    """The database was written by a newer version of the application."""


def migrate(engine: Engine) -> None:
    """Create the schema in a new database. Does not write to an up-to-date one."""
    with engine.begin() as connection:
        version = connection.execute(text("PRAGMA user_version")).scalar_one()
        if version > SCHEMA_VERSION:
            raise SchemaError(
                f"Database schema version {version} is newer than supported ({SCHEMA_VERSION})"
            )
        if version < SCHEMA_VERSION:
            metadata.create_all(connection)
            # Set last: an interrupted creation is completed at the next start.
            connection.execute(text(f"PRAGMA user_version = {SCHEMA_VERSION}"))
