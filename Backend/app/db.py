"""SQLite connection and schema migration helpers for AEGIS."""
from __future__ import annotations

import sqlite3
from pathlib import Path


DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "aegis.db"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open a row-addressable SQLite connection with foreign keys enabled."""
    connection = sqlite3.connect(str(path or DEFAULT_DB_PATH), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def migrate_connection(connection: sqlite3.Connection) -> None:
    """Apply idempotent additive migrations to an existing AEGIS database."""
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sim_runs'"
    ).fetchone()
    if not exists:
        raise RuntimeError("Expected existing sim_runs table; refusing to initialize a second schema")
    for version, name in ((1, "001_phase1.sql"), (2, "002_phase4_frames.sql"),
                          (3, "003_phase4_visible_night.sql")):
        has_version_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ).fetchone()
        applied = has_version_table and connection.execute(
            "SELECT 1 FROM schema_version WHERE version = ?", (version,)
        ).fetchone()
        if applied:
            continue
        migration = MIGRATIONS_DIR / name
        try:
            connection.executescript(migration.read_text(encoding="utf-8"))
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise


def migrate(path: str | Path | None = None) -> None:
    """Open, migrate, and close a database. Call only after backing it up."""
    connection = connect(path)
    try:
        migrate_connection(connection)
    finally:
        connection.close()
