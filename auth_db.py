"""SQLite storage and stable local ownership, preserving legacy account rows."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("JARVIS_DATABASE", str(BASE_DIR / "jarvis.sqlite3")))


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db() -> None:
    # Keep the original schema so upgrading never deletes or reassigns history.
    # These tables no longer enable registration or authentication routes.
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                avatar_url TEXT,
                email_verified INTEGER NOT NULL DEFAULT 0,
                password_hash TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS oauth_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                provider_subject TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(provider, provider_subject),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_oauth_accounts_user_id
            ON oauth_accounts(user_id);
            """
        )


def ensure_local_user() -> int:
    """A stable local workspace keeps existing account histories untouched."""
    with get_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO users (email, display_name, email_verified) VALUES (?, ?, 0)",
            ("__jarvis_local__@localhost", "You"),
        )
        row = db.execute(
            "SELECT id FROM users WHERE email = ?", ("__jarvis_local__@localhost",)
        ).fetchone()
        return int(row["id"])
