"""End-to-end integration tests for Part 5 (handle_message) against live Neon PostgreSQL."""

import unittest
import uuid
from unittest.mock import MagicMock
from src.brain import BrainCommand
from src.db import get_conn
from src.pipeline import ERROR_REPLY, handle_message


class TestPart5Integration(unittest.TestCase):
    def setUp(self):
        self.chat_id = str(uuid.uuid4())
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO wedding (name) VALUES ('Test Wedding') RETURNING id")
                self.wedding_id = str(cur.fetchone()["id"])
                cur.execute(
                    "INSERT INTO members (wedding_id, name, role, can_approve) "
                    "VALUES (%s, 'Rajeev', 'admin', true) RETURNING id",
                    (self.wedding_id,),
                )
                self.admin_id = str(cur.fetchone()["id"])

    def tearDown(self):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE TABLE ledger, payments, event_vendors, vendors, events, "
                    "chat_state, messages, members, wedding CASCADE;"
                )

    def test_full_update_approval_query_chat_and_error_flow(self):
        brain = MagicMock()
        mouth = MagicMock()
        mouth.phrase_small_talk.return_value = "Hello! How can I help with the wedding?"
        mouth.phrase_query_result.return_value = "Haldi is on 2027-02-13."

        with get_conn() as conn:
            # 1. CHAT -> Mouth small talk
            brain.classify_and_extract_many.return_value = [
                BrainCommand("CHAT", "small_talk", {"intent": "greeting"})
            ]
            r1 = handle_message(conn, self.chat_id, self.admin_id, "hi", brain=brain, mouth=mouth)
            self.assertIn("Hello!", r1)

            # 2. UPDATE -> Hand + FL + Ask Family template
            brain.classify_and_extract_many.return_value = [
                BrainCommand(
                    "UPDATE",
                    "create_event",
                    {"name": "Haldi", "event_date": "2027-02-13", "guests_min": 100, "guests_max": 100},
                )
            ]
            r2 = handle_message(conn, self.chat_id, self.admin_id, "Add Haldi on 13 Feb for 100 guests", brain=brain, mouth=mouth)
            self.assertIn("Haldi", r2)
            self.assertIn("Reply yes or no.", r2)

            # 3. Gate "yes" -> commits event + ledger, clears pending
            r3 = handle_message(conn, self.chat_id, self.admin_id, "yes", brain=brain, mouth=mouth)
            self.assertIn("Done", r3)

            # 4. QUERY -> Eye + FL + Mouth
            brain.classify_and_extract_many.return_value = [
                BrainCommand("QUERY", "event_schedule", {"event_name": "Haldi"})
            ]
            r4 = handle_message(conn, self.chat_id, self.admin_id, "When is Haldi?", brain=brain, mouth=mouth)
            self.assertEqual(r4, "Haldi is on 2027-02-13.")

            # 5. Error -> safe reply, nothing saved
            brain.classify_and_extract_many.side_effect = RuntimeError("boom")
            r5 = handle_message(conn, self.chat_id, self.admin_id, "bad input", brain=brain, mouth=mouth)
            self.assertEqual(r5, ERROR_REPLY)

            # Verify Haldi + 1 ledger row + 10 logged messages (5 user + 5 bot)
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS cnt FROM events WHERE wedding_id = %s", (self.wedding_id,))
                self.assertEqual(cur.fetchone()["cnt"], 1)
                cur.execute("SELECT count(*) AS cnt FROM ledger WHERE wedding_id = %s", (self.wedding_id,))
                self.assertEqual(cur.fetchone()["cnt"], 1)
                cur.execute("SELECT count(*) AS cnt FROM messages WHERE chat_id = %s", (self.chat_id,))
                self.assertEqual(cur.fetchone()["cnt"], 10)


if __name__ == "__main__":
    unittest.main()
