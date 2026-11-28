from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from werkzeug.security import check_password_hash, generate_password_hash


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


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_user_by_id(user_id: int):
    with get_db() as db:
        return db.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone()


def find_user_by_email(email: str):
    with get_db() as db:
        return db.execute("SELECT * FROM users WHERE email = ?", (normalize_email(email),)).fetchone()


def find_oauth_user(provider: str, provider_subject: str):
    with get_db() as db:
        return db.execute(
            """
            SELECT users.* FROM users
            JOIN oauth_accounts ON oauth_accounts.user_id = users.id
            WHERE oauth_accounts.provider = ?
              AND oauth_accounts.provider_subject = ?
              AND users.is_active = 1
            """,
            (provider, provider_subject),
        ).fetchone()


def create_email_user(email: str, display_name: str, password: str):
    normalized = normalize_email(email)
    password_hash = generate_password_hash(password)
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO users (email, display_name, email_verified, password_hash)
            VALUES (?, ?, 0, ?)
            """,
            (normalized, display_name.strip()[:120] or normalized.split("@")[0], password_hash),
        )
        return db.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()


def create_google_user(email: str, display_name: str, avatar_url: str | None, provider_subject: str):
    normalized = normalize_email(email)
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO users (email, display_name, avatar_url, email_verified)
            VALUES (?, ?, ?, 1)
            """,
            (normalized, display_name.strip()[:120] or normalized.split("@")[0], avatar_url),
        )
        user_id = cursor.lastrowid
        db.execute(
            """
            INSERT INTO oauth_accounts (user_id, provider, provider_subject)
            VALUES (?, 'google', ?)
            """,
            (user_id, provider_subject),
        )
        return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def link_google_account(user_id: int, provider_subject: str) -> None:
    with get_db() as db:
        db.execute(
            """
            INSERT OR IGNORE INTO oauth_accounts (user_id, provider, provider_subject)
            VALUES (?, 'google', ?)
            """,
            (user_id, provider_subject),
        )


def verify_password(user, password: str) -> bool:
    password_hash = user["password_hash"] if user else None
    return bool(password_hash and check_password_hash(password_hash, password))
