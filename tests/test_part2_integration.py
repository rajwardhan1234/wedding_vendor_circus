"""Integration tests joining Memory + Gate + Brain against live Neon PostgreSQL."""

import io
import json
import unittest
import uuid
from unittest.mock import patch
from src.brain import Brain
from src.db import get_conn
from src.gate import evaluate_gate
from src.memory import Memory


class TestPart2Integration(unittest.TestCase):
    def setUp(self):
        self.chat_id = str(uuid.uuid4())
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO wedding (name) VALUES ('Test Wedding') RETURNING id")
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

    def test_gate_passes_to_brain_and_pending_bypasses_brain(self):
        brain = Brain(api_url="https://example.com/v1/chat/completions", api_key="test-key")
        fake_api_resp = {
            "choices": [
                {
                    "message": {
                        "content": '{"route":"CHAT","command":"small_talk","args":{"intent":"greeting"}}'
                    }
                }
            ]
        }

        with get_conn() as conn:
            mem = Memory(conn)

            # 1. User says "hi" with no pending item -> Gate passes through -> Brain returns CHAT
            mem.log_message(self.wedding_id, self.chat_id, "user", "hi", self.member_id)
            pending = mem.get_active_pending(self.chat_id)
            gate_res = evaluate_gate("hi", pending)
            self.assertFalse(gate_res.resolved)

            mock_resp = io.BytesIO(json.dumps(fake_api_resp).encode("utf-8"))
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = lambda s, *a: None
            with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
                cmd = brain.classify_and_extract("hi", mem.get_recent_turns(self.chat_id))
            self.assertTrue(mock_open.called)
            self.assertEqual(cmd.route, "CHAT")
            self.assertEqual(cmd.command, "small_talk")

            # 2. Set pending approval -> user says "yes" -> Gate resolves & Brain is NOT called
            mem.set_pending(
                self.chat_id,
                self.wedding_id,
                {"type": "approval", "proposal": {"event": "Haldi"}, "findings": []},
                self.member_id,
            )
            gate_res2 = evaluate_gate("yes", mem.get_active_pending(self.chat_id))
            self.assertTrue(gate_res2.resolved)
            self.assertEqual(gate_res2.decision, "yes")


if __name__ == "__main__":
    unittest.main()
