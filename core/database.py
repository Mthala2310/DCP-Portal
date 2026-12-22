"""Shared SQLite connections for persistent portal data."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from core.config import get_settings


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    """Open a short-lived connection and commit or roll back its transaction."""
    path = Path(get_settings().SQLITE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    """Create the persistent account, session, and audit tables if needed."""
    with database() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                nama_lengkap TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('Admin', 'PIC', 'Viewer')),
                status TEXT NOT NULL CHECK (status IN ('Active', 'Inactive')),
                last_login TEXT NOT NULL DEFAULT '',
                legacy_gas INTEGER NOT NULL DEFAULT 0 CHECK (legacy_gas IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions(user_id);
            CREATE TABLE IF NOT EXISTS audit_logs (
                log_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                username TEXT NOT NULL,
                action TEXT NOT NULL,
                target_sheet TEXT NOT NULL,
                record_id TEXT NOT NULL,
                summary_change TEXT NOT NULL,
                source_log_id TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS audit_timestamp_idx ON audit_logs(timestamp DESC);
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(audit_logs)")}
        if "source_log_id" not in columns:
            connection.execute("ALTER TABLE audit_logs ADD COLUMN source_log_id TEXT NOT NULL DEFAULT ''")
