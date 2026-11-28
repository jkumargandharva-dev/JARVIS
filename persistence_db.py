from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from auth_db import get_db


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_persistence_db() -> None:
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL DEFAULT 'New Chat',
                is_temporary INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                attachment_name TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                settings_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
            ON conversations(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
            ON messages(conversation_id, created_at ASC);
            """
        )
        columns = {row[1] for row in db.execute("PRAGMA table_info(conversations)").fetchall()}
        if "is_pinned" not in columns:
            db.execute("ALTER TABLE conversations ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")


def list_conversations(user_id: int, include_temporary: bool = False):
    with get_db() as db:
        if include_temporary:
            return db.execute(
                "SELECT * FROM conversations WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
        return db.execute(
            """
            SELECT * FROM conversations
            WHERE user_id = ? AND is_temporary = 0
            ORDER BY updated_at DESC
            """,
            (user_id,),
        ).fetchall()


def create_conversation(user_id: int, title: str, temporary: bool = False) -> int:
    now = _now()
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO conversations (user_id, title, is_temporary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, title.strip()[:160] or "New Chat", int(temporary), now, now),
        )
        return int(cursor.lastrowid)


def add_message(user_id: int, conversation_id: int, role: str, content: str, attachment_name: str | None = None) -> bool:
    if role not in {"user", "assistant"} or not content.strip():
        return False
    now = _now()
    with get_db() as db:
        owned = db.execute(
            "SELECT id, is_temporary FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if owned is None or bool(owned["is_temporary"]):
            return False
        db.execute(
            """
            INSERT INTO messages (conversation_id, role, content, attachment_name, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conversation_id, role, content.strip()[:30000], attachment_name, now),
        )
        db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        return True


def get_conversation(user_id: int, conversation_id: int):
    with get_db() as db:
        conversation = db.execute(
            "SELECT * FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if conversation is None:
            return None
        messages = db.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, id ASC",
            (conversation_id,),
        ).fetchall()
        return conversation, messages


def delete_conversation(user_id: int, conversation_id: int) -> bool:
    with get_db() as db:
        cursor = db.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        )
        return cursor.rowcount == 1


def set_conversation_pinned(user_id: int, conversation_id: int, pinned: bool) -> bool:
    with get_db() as db:
        cursor = db.execute(
            "UPDATE conversations SET is_pinned = ? WHERE id = ? AND user_id = ?",
            (int(bool(pinned)), conversation_id, user_id),
        )
        return cursor.rowcount == 1


def update_conversation(user_id: int, conversation_id: int, *, title: str | None = None, pinned: bool | None = None) -> bool:
    assignments: list[str] = []
    values: list[Any] = []
    if title is not None:
        assignments.append("title = ?")
        values.append(title)
    if pinned is not None:
        assignments.append("is_pinned = ?")
        values.append(int(pinned))
    if not assignments:
        return False
    with get_db() as db:
        cursor = db.execute(
            f"UPDATE conversations SET {', '.join(assignments)} WHERE id = ? AND user_id = ?",
            (*values, conversation_id, user_id),
        )
        return cursor.rowcount == 1


def add_exchange(user_id: int, conversation_id: int, question: str, reply: str) -> bool:
    """Persist a complete turn in one transaction, or persist neither message."""
    if not isinstance(question, str) or not isinstance(reply, str) or not question.strip() or not reply.strip():
        return False
    if len(question) > 50_000 or len(reply) > 120_000:
        return False
    now = _now()
    with get_db() as db:
        owned = db.execute(
            "SELECT is_temporary FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if owned is None or bool(owned["is_temporary"]):
            return False
        db.executemany(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            [
                (conversation_id, "user", question.strip(), now),
                (conversation_id, "assistant", reply.strip(), now),
            ],
        )
        db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        return True


def get_settings(user_id: int) -> dict[str, Any]:
    with get_db() as db:
        row = db.execute("SELECT settings_json FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return {}
        try:
            value = json.loads(row["settings_json"])
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError):
            return {}


def save_settings(user_id: int, settings: dict[str, Any]) -> None:
    # The API validates the size; never truncate JSON into an unreadable value.
    payload = json.dumps(settings, ensure_ascii=False)
    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_settings (user_id, settings_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                settings_json = excluded.settings_json,
                updated_at = excluded.updated_at
            """,
            (user_id, payload, _now()),
        )


def import_conversation(user_id: int, title: str, messages: list[dict[str, str]]) -> int | None:
    conversation_id = create_conversation(user_id, title, temporary=False)
    imported = 0
    for message in messages[:100]:
        if add_message(user_id, conversation_id, message.get("role", ""), message.get("text", "")):
            imported += 1
    if imported == 0:
        delete_conversation(user_id, conversation_id)
        return None
    return conversation_id
