"""Memory layer backed by Neon PostgreSQL (messages + chat_state). Zero in-RAM state."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


class Memory:
    """Reads and writes chat history and pending state directly in PostgreSQL."""

    def __init__(self, conn):
        self.conn = conn

    def log_message(
        self,
        wedding_id: str,
        chat_id: str,
        role: str,
        text: str,
        member_id: str | None = None,
    ) -> dict[str, Any]:
        """Append a user or bot message to the append-only messages table."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO messages (wedding_id, chat_id, member_id, role, text)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, wedding_id, chat_id, member_id, role, text, created_at
                """,
                (wedding_id, chat_id, member_id, role, text),
            )
            return dict(cur.fetchone())

    def get_recent_turns(self, chat_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """Return the most recent messages for chat_id in chronological order."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, wedding_id, chat_id, member_id, role, text, created_at
                FROM messages
                WHERE chat_id = %s
                ORDER BY created_at DESC, ctid DESC
                LIMIT %s
                """,
                (chat_id, limit),
            )
            rows = [dict(r) for r in cur.fetchall()]
        rows.reverse()
        return rows

    def get_chat_state(self, chat_id: str) -> dict[str, Any] | None:
        """Fetch chat_state for chat_id; returns None if not initialized."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT chat_id, wedding_id, member_id, pending, pending_expires_at, updated_at
                FROM chat_state
                WHERE chat_id = %s
                """,
                (chat_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def get_active_pending(
        self, chat_id: str, now: datetime | None = None
    ) -> dict[str, Any] | None:
        """Return pending item if present and not expired; clears expired pending."""
        state = self.get_chat_state(chat_id)
        if not state or state["pending"] is None:
            return None

        expires_at = state.get("pending_expires_at")
        if expires_at is not None:
            ref_now = now or datetime.now(timezone.utc)
            if expires_at <= ref_now:
                self.clear_pending(chat_id)
                return None

        return state["pending"]

    def set_pending(
        self,
        chat_id: str,
        wedding_id: str,
        pending: dict[str, Any],
        member_id: str | None = None,
        expires_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Upsert chat_state with a pending approval or question."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO chat_state (chat_id, wedding_id, member_id, pending, pending_expires_at, updated_at)
                VALUES (%s, %s, %s, %s::jsonb, %s, now())
                ON CONFLICT (chat_id) DO UPDATE SET
                    wedding_id = EXCLUDED.wedding_id,
                    member_id = COALESCE(EXCLUDED.member_id, chat_state.member_id),
                    pending = EXCLUDED.pending,
                    pending_expires_at = EXCLUDED.pending_expires_at,
                    updated_at = now()
                RETURNING chat_id, wedding_id, member_id, pending, pending_expires_at, updated_at
                """,
                (chat_id, wedding_id, member_id, json.dumps(pending), expires_at),
            )
            return dict(cur.fetchone())

    def clear_pending(self, chat_id: str) -> None:
        """Clear pending and pending_expires_at for chat_id."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE chat_state
                SET pending = NULL, pending_expires_at = NULL, updated_at = now()
                WHERE chat_id = %s
                """,
                (chat_id,),
            )
