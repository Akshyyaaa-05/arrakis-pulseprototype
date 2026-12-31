"""SQLite connection management and schema initialization.

This module keeps two concerns separate:
1. Request-scoped connection management (get_db, close_db, check_db_connection).
2. One-time schema initialization at app startup (SCHEMA_STATEMENTS, init_db).
"""

from pathlib import Path
import sqlite3
from flask import current_app, g


# ---------------------------------------------------------------------------
# Schema initialization (future milestones will register CREATE TABLE statements)
# ---------------------------------------------------------------------------

SCHEMA_STATEMENTS: list[str] = []


def _open_connection(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection and ensure the parent folder exists."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=5.0)
    # Return rows that behave like dictionaries (access columns by name).
    connection.row_factory = sqlite3.Row
    return connection


def init_db(app) -> None:
    """Initialize the SQLite database file and apply schema statements.

    No feature-specific tables are created in Milestone 1.
    """
    connection = _open_connection(app.config["DATABASE_PATH"])
    try:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.commit()
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Request-scoped connection management
# ---------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    """Return the SQLite connection for the current Flask request."""
    if "db" not in g:
        g.db = _open_connection(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(error=None) -> None:
    """Close the current request's SQLite connection, if one was opened."""
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def check_db_connection() -> bool:
    """Verify the active database responds to a lightweight query."""
    db = get_db()
    row = db.execute("SELECT 1 AS ok").fetchone()
    return row is not None and row["ok"] == 1


# ---------------------------------------------------------------------------
# Flask integration
# ---------------------------------------------------------------------------

def init_app(app) -> None:
    """Wire database teardown and run schema initialization once per app."""
    if app.extensions.get("arrakis_db_initialized"):
        return

    app.teardown_appcontext(close_db)
    init_db(app)
    app.extensions["arrakis_db_initialized"] = True
