"""End-to-end flow tests for src/pipeline.py using a stub Brain against live Neon."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from src.brain import BrainCommand
from src.db import get_conn
from src.memory import Memory
from src.pipeline import ERROR_REPLY, handle_message


class TestPipelineFlows(unittest.TestCase):
    def setUp(self):
        self.chat_id = str(uuid.uuid4())
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO wedding (name, wedding_date) VALUES ('Flow Wedding', '2027-02-15') RETURNING id"
                )
                self.wedding_id = str(cur.fetchone()["id"])
                cur.execute(
                    "INSERT INTO members (wedding_id, name, role, can_approve) "
                    "VALUES (%s, 'Rajeev', 'admin', true) RETURNING id",
                    (self.wedding_id,),
                )
                self.rajeev_id = str(cur.fetchone()["id"])
                cur.execute(
                    "INSERT INTO members (wedding_id, name, role, can_approve) "
                    "VALUES (%s, 'Anju', 'member', false) RETURNING id",
                    (self.wedding_id,),
                )
                self.anju_id = str(cur.fetchone()["id"])

    def tearDown(self):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE TABLE ledger, payments, event_vendors, vendors, events, "
                    "chat_state, messages, members, wedding CASCADE;"
                )

    def _stub_mouth(self):
        mouth = MagicMock()
        mouth.phrase_query_result.return_value = "Here are the wedding details."
        mouth.phrase_small_talk.return_value = "Hello!"
        return mouth

    def test_1_bad_date_asks_question_then_valid_date_produces_approval(self):
        brain = MagicMock()
        brain.classify_and_extract_many.return_value = [
            BrainCommand("UPDATE", "create_event", {"name": "Haldi", "event_date": "next friday"})
        ]
        mouth = self._stub_mouth()

        with get_conn() as conn:
            r1 = handle_message(conn, self.chat_id, self.rajeev_id, "Haldi next friday", brain=brain, mouth=mouth)
            self.assertIn("couldn't read 'next friday' as a date", r1)

            r2 = handle_message(conn, self.chat_id, self.rajeev_id, "13 Feb 2027", brain=brain, mouth=mouth)
            self.assertIn("Haldi", r2)
            self.assertIn("2027-02-13", r2)
            self.assertIn("Reply yes or no.", r2)

    def test_2_same_payment_a_day_later_flagged_as_duplicate_payment(self):
        brain = MagicMock()
        mouth = self._stub_mouth()
        with get_conn() as conn:
            # Create vendor + first payment
            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "create_vendor", {"name": "Royal Decorators", "quote_amount": 150000, "quote_type": "total"})
            ]
            handle_message(conn, self.chat_id, self.rajeev_id, "add Royal Decorators", brain=brain, mouth=mouth)
            handle_message(conn, self.chat_id, self.rajeev_id, "yes", brain=brain, mouth=mouth)

            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "record_payment", {"vendor_name": "Royal Decorators", "amount": 50000, "paid_on": "2027-02-01"})
            ]
            handle_message(conn, self.chat_id, self.rajeev_id, "paid 50000 on 1 Feb 2027", brain=brain, mouth=mouth)
            handle_message(conn, self.chat_id, self.rajeev_id, "yes", brain=brain, mouth=mouth)

            # Second equal payment reported a day later
            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "record_payment", {"vendor_name": "Royal Decorators", "amount": 50000, "paid_on": "2027-02-02"})
            ]
            r = handle_message(conn, self.chat_id, self.anju_id, "paid 50000 on 2 Feb 2027", brain=brain, mouth=mouth)
            self.assertIn("duplicate_payment", r)
            self.assertIn("Rajeev already recorded", r)

    def test_3_off_topic_question_during_missing_field_drops_old_question(self):
        brain = MagicMock()
        mouth = self._stub_mouth()
        with get_conn() as conn:
            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "create_event", {"name": "Haldi", "event_date": "next friday"})
            ]
            handle_message(conn, self.chat_id, self.rajeev_id, "Haldi next friday", brain=brain, mouth=mouth)

            brain.classify_and_extract_many.return_value = [
                BrainCommand("QUERY", "wedding_summary", {})
            ]
            r = handle_message(conn, self.chat_id, self.rajeev_id, "what is the wedding summary?", brain=brain, mouth=mouth)
            self.assertIn("dropped my earlier question", r)
            self.assertIn("Here are the wedding details.", r)
            self.assertIsNone(Memory(conn).get_active_pending(self.chat_id))

    def test_4_new_update_while_approval_pending_preserves_old_approval(self):
        brain = MagicMock()
        mouth = self._stub_mouth()
        with get_conn() as conn:
            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "create_event", {"name": "Haldi", "event_date": "2027-02-13"})
            ]
            handle_message(conn, self.chat_id, self.rajeev_id, "add Haldi", brain=brain, mouth=mouth)

            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "create_event", {"name": "Sangeet", "event_date": "2027-02-14"})
            ]
            r = handle_message(conn, self.chat_id, self.rajeev_id, "add Sangeet", brain=brain, mouth=mouth)
            self.assertIn("A change is still waiting for approval", r)
            self.assertIn("Haldi", r)
            pending = Memory(conn).get_active_pending(self.chat_id)
            self.assertEqual(pending["proposal"]["args"]["name"], "Haldi")

    def test_5_anju_yes_blocked_and_pending_remains(self):
        brain = MagicMock()
        mouth = self._stub_mouth()
        with get_conn() as conn:
            brain.classify_and_extract_many.return_value = [
                BrainCommand("UPDATE", "create_event", {"name": "Haldi", "event_date": "2027-02-13"})
            ]
            handle_message(conn, self.chat_id, self.anju_id, "add Haldi", brain=brain, mouth=mouth)

            r = handle_message(conn, self.chat_id, self.anju_id, "yes", brain=brain, mouth=mouth)
            self.assertIn("Only an approver", r)
            self.assertIsNotNone(Memory(conn).get_active_pending(self.chat_id))

    def test_6_expired_pending_item_is_cleared(self):
        with get_conn() as conn:
            mem = Memory(conn)
            expired = datetime.now(timezone.utc) - timedelta(minutes=1)
            mem.set_pending(
                self.chat_id,
                self.wedding_id,
                {"type": "approval", "proposal": {"command": "create_event", "args": {"name": "Haldi"}}, "findings": []},
                self.rajeev_id,
                expires_at=expired,
            )
            r = handle_message(conn, self.chat_id, self.rajeev_id, "yes", brain=MagicMock(), mouth=self._stub_mouth())
            self.assertEqual(r, "There's nothing waiting for approval.")
            self.assertIsNone(mem.get_active_pending(self.chat_id))

    def test_7_feb_13_is_wrong_reasks_pick_option(self):
        with get_conn() as conn:
            mem = Memory(conn)
            mem.set_pending(
                self.chat_id,
                self.wedding_id,
                {
                    "type": "question",
                    "kind": "pick_option",
                    "options": ["Feb 13", "Feb 14"],
                    "context": {},
                },
                self.rajeev_id,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
            r = handle_message(conn, self.chat_id, self.rajeev_id, "Feb 13 is wrong", brain=MagicMock(), mouth=self._stub_mouth())
            self.assertEqual(r, "Please reply 1 or 2.")

    def test_8_commit_failure_clears_pending_and_retry_works(self):
        brain = MagicMock()
        mouth = self._stub_mouth()
        brain.classify_and_extract_many.return_value = [
            BrainCommand("UPDATE", "create_event", {"name": "Haldi", "event_date": "2027-02-13"})
        ]
        with get_conn() as conn:
            handle_message(conn, self.chat_id, self.rajeev_id, "add Haldi", brain=brain, mouth=mouth)

            with patch("src.hand.Hand.commit_proposal", side_effect=RuntimeError("DB blip")):
                r_fail = handle_message(conn, self.chat_id, self.rajeev_id, "yes", brain=brain, mouth=mouth)
            self.assertIn(ERROR_REPLY, r_fail)
            self.assertIn("pending change was cancelled", r_fail)
            self.assertIsNone(Memory(conn).get_active_pending(self.chat_id))

            # Retry works cleanly
            handle_message(conn, self.chat_id, self.rajeev_id, "add Haldi", brain=brain, mouth=mouth)
            r_ok = handle_message(conn, self.chat_id, self.rajeev_id, "yes", brain=brain, mouth=mouth)
            self.assertIn("Done", r_ok)


if __name__ == "__main__":
    unittest.main()
