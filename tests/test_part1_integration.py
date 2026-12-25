"""Integration tests joining Memory + Gate against live Neon PostgreSQL."""

import unittest
import uuid
from src.db import get_conn
from src.gate import evaluate_gate
from src.memory import Memory


class TestPart1Integration(unittest.TestCase):
    def setUp(self):
        self.chat_id = str(uuid.uuid4())
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO wedding (name) VALUES ('Test Wedding') RETURNING id"
                )
                self.wedding_id = str(cur.fetchone()["id"])
                cur.execute(
                    "INSERT INTO members (wedding_id, name, role, can_approve) "
                    "VALUES (%s, 'TestUser', 'admin', true) RETURNING id",
                    (self.wedding_id,),
                )
                self.member_id = str(cur.fetchone()["id"])

    def tearDown(self):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE TABLE ledger, payments, event_vendors, vendors, events, "
                    "chat_state, messages, members, wedding CASCADE;"
                )

    def test_memory_and_gate_approval_flow(self):
        with get_conn() as conn:
            mem = Memory(conn)

            # 1. No pending -> Gate passes through
            mem.log_message(self.wedding_id, self.chat_id, "user", "add haldi", self.member_id)
            pending = mem.get_active_pending(self.chat_id)
            self.assertIsNone(pending)
            self.assertFalse(evaluate_gate("add haldi", pending).resolved)

            # 2. Set pending approval in Neon
            proposal = {"type": "approval", "proposal": {"event": "Haldi"}, "findings": []}
            mem.set_pending(self.chat_id, self.wedding_id, proposal, self.member_id)

            # 3. User replies "yes" -> Gate resolves & Memory clears pending
            mem.log_message(self.wedding_id, self.chat_id, "user", "yes", self.member_id)
            active = mem.get_active_pending(self.chat_id)
            gate_res = evaluate_gate("yes", active)
            self.assertTrue(gate_res.resolved)
            self.assertEqual(gate_res.decision, "yes")

            mem.clear_pending(self.chat_id)
            self.assertIsNone(mem.get_active_pending(self.chat_id))

            # 4. Recent turns persisted in chronological order
            turns = mem.get_recent_turns(self.chat_id, limit=5)
            self.assertEqual([t["text"] for t in turns], ["add haldi", "yes"])


if __name__ == "__main__":
    unittest.main()
