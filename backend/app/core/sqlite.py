"""Shared SQLite connection policy for PolyGen's local metadata store.

WAL allows readers to continue while a writer commits. SQLite still permits
only one writer at a time, so every connection receives a bounded busy timeout.
"""
import sqlite3
from pathlib import Path


DEFAULT_BUSY_TIMEOUT_MS = 30_000


def connect_database(database_path, *, timeout_seconds=30, isolation_level="DEFERRED"):
    """Open a configured SQLite connection without changing the database schema."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=timeout_seconds, isolation_level=isolation_level)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute(f"PRAGMA busy_timeout={DEFAULT_BUSY_TIMEOUT_MS}")
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        if str(mode).lower() != "wal":
            try:
                connection.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                # Another process may have enabled WAL during first-use startup.
                mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
                if str(mode).lower() != "wal":
                    raise
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection
    except Exception:
        connection.close()
        raise


def ensure_columns(connection, table, definitions):
    """Add missing columns using identifiers and definitions from service schema code."""
    def missing_columns():
        existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        return definitions.keys() - existing

    if not missing_columns():
        return

    # Another process may be migrating the same database. Recheck under
    # SQLite's write lock before attempting any ALTER TABLE statements.
    connection.execute("BEGIN IMMEDIATE")
    try:
        for column in sorted(missing_columns()):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definitions[column]}")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
