"""Controller-only local SQLite bootstrap; no conversation or credential writer."""

from __future__ import annotations

from pathlib import Path
import sqlite3

APPLICATION_ID = 0x4C414943  # LAIC
SCHEMA_VERSION = 1


class StoreError(RuntimeError):
    """The SQLite file could not be safely initialized or opened."""


def _migrate(connection: sqlite3.Connection) -> None:
    if connection.in_transaction:
        raise StoreError("Migration must start outside another transaction")
    try:
        connection.execute("BEGIN IMMEDIATE")
        app_id = connection.execute("PRAGMA application_id").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if app_id == 0 and version == 0:
            existing = connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' LIMIT 1"
            ).fetchone()
            if existing:
                raise StoreError("This is not an empty or initialized Companion store")
            connection.execute(
                "CREATE VIRTUAL TABLE memory_search USING fts5(text, content='')"
            )
            connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        elif app_id == APPLICATION_ID and version == SCHEMA_VERSION:
            # Resolve the FTS table without reading indexed conversation content.
            connection.execute("SELECT rowid FROM memory_search LIMIT 0")
        else:
            raise StoreError("Unsupported store identity or schema version")
        connection.commit()
    except BaseException:
        if connection.in_transaction:
            connection.rollback()
        raise


def open_store(path: Path | None = None) -> sqlite3.Connection:
    """Open a disposable in-memory store by default; caller owns the connection."""
    database = ":memory:" if path is None else str(path.absolute())
    try:
        connection = sqlite3.connect(database, uri=False)
    except sqlite3.Error:
        raise StoreError("Cannot open the Companion SQLite store") from None
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        _migrate(connection)
    except sqlite3.Error:
        connection.close()
        raise StoreError("SQLite could not initialize the store; check FTS5 and the existing schema") from None
    except BaseException:
        connection.close()
        raise
    return connection
