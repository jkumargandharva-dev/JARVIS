from __future__ import annotations

import sqlite3

import pytest


def test_exchange_rolls_back_both_messages_when_second_insert_fails(application):
    from auth_db import get_db
    from persistence_db import add_exchange, create_conversation, get_conversation

    owner = application.config["LOCAL_USER_ID"]
    conversation_id = create_conversation(owner, "Atomic turn")
    with get_db() as db:
        db.executescript("""
            CREATE TRIGGER reject_assistant BEFORE INSERT ON messages
            WHEN NEW.role = 'assistant'
            BEGIN
                SELECT RAISE(ABORT, 'Injected write failure');
            END;
        """)

    with pytest.raises(sqlite3.IntegrityError):
        add_exchange(owner, conversation_id, "Question", "Answer")
    assert get_conversation(owner, conversation_id)[1] == []

    with get_db() as db:
        db.execute("DROP TRIGGER reject_assistant")
    assert add_exchange(owner, conversation_id, "Question", "Answer")
    assert len(get_conversation(owner, conversation_id)[1]) == 2


def test_database_initialization_preserves_existing_history(application):
    from auth_db import ensure_local_user, init_db
    from persistence_db import add_exchange, create_conversation, get_conversation, init_persistence_db

    owner = application.config["LOCAL_USER_ID"]
    conversation_id = create_conversation(owner, "Existing history")
    assert add_exchange(owner, conversation_id, "Existing question", "Existing answer")

    init_db()
    init_persistence_db()
    assert ensure_local_user() == owner
    conversation, rows = get_conversation(owner, conversation_id)
    assert conversation["title"] == "Existing history"
    assert [row["content"] for row in rows] == ["Existing question", "Existing answer"]


def test_temporary_chat_does_not_persist_a_message_pair(application):
    from persistence_db import add_exchange, create_conversation, get_conversation, list_conversations

    owner = application.config["LOCAL_USER_ID"]
    conversation_id = create_conversation(owner, "Temporary", temporary=True)
    assert add_exchange(owner, conversation_id, "Question", "Answer") is False
    assert get_conversation(owner, conversation_id)[1] == []
    assert list_conversations(owner) == []
