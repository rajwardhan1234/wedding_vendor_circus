"""Unit tests for Memory (mocked PostgreSQL connection)."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from src.memory import Memory


class TestMemory(unittest.TestCase):
    def _mock_conn(self, fetchone_val=None, fetchall_val=None):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.return_value = fetchone_val
        cur.fetchall.return_value = fetchall_val or []
        conn.cursor.return_value.__enter__.return_value = cur
        return conn, cur

    def test_get_active_pending_returns_none_when_expired(self):
        expired = datetime.now(timezone.utc) - timedelta(minutes=5)
        conn, cur = self._mock_conn(
            fetchone_val={
                "chat_id": "c1",
                "wedding_id": "w1",
                "member_id": "m1",
                "pending": {"type": "approval", "proposal": {}, "findings": []},
                "pending_expires_at": expired,
                "updated_at": expired,
            }
        )
        mem = Memory(conn)
        result = mem.get_active_pending("c1")
        self.assertIsNone(result)
        # Verify clear_pending UPDATE was executed
        self.assertEqual(cur.execute.call_count, 2)
        self.assertIn("SET pending = NULL", cur.execute.call_args_list[1][0][0])

    def test_get_active_pending_returns_item_when_valid(self):
        future = datetime.now(timezone.utc) + timedelta(minutes=10)
        pending = {"type": "approval", "proposal": {"x": 1}, "findings": []}
        conn, _ = self._mock_conn(
            fetchone_val={
                "chat_id": "c1",
                "wedding_id": "w1",
                "member_id": "m1",
                "pending": pending,
                "pending_expires_at": future,
                "updated_at": future,
            }
        )
        mem = Memory(conn)
        self.assertEqual(mem.get_active_pending("c1"), pending)

    def test_get_recent_turns_reverses_desc_order(self):
        rows = [
            {"id": "2", "text": "second"},
            {"id": "1", "text": "first"},
        ]
        conn, _ = self._mock_conn(fetchall_val=rows)
        mem = Memory(conn)
        turns = mem.get_recent_turns("c1", limit=2)
        self.assertEqual([t["id"] for t in turns], ["1", "2"])


if __name__ == "__main__":
    unittest.main()
