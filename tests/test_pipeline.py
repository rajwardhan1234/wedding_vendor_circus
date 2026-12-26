"""Unit tests for src/pipeline.py (format_approval_question & error handling)."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from src.brain import BrainCommand
from src.pipeline import ERROR_REPLY, format_approval_question, handle_message


class TestPipeline(unittest.TestCase):
    def test_format_approval_question_template(self):
        proposals = [
            {"command": "create_event", "args": {"name": "Haldi", "event_date": "2027-02-13", "venue": None}}
        ]
        findings = [{"kind": "event_clash", "message": "Overlaps with Sangeet"}]
        text = format_approval_question(proposals, findings)
        self.assertIn("create_event: name=Haldi, event_date=2027-02-13", text)
        self.assertIn("[event_clash] Overlaps with Sangeet", text)
        self.assertTrue(text.endswith("Reply yes or no."))

    def test_format_approval_question_renders_changes_diff(self):
        proposals = [
            {
                "command": "update_event",
                "args": {"name": "Wedding", "event_date": "2027-02-20"},
                "changes": [{"field": "event_date", "old": "2027-02-15", "new": "2027-02-20"}],
            }
        ]
        text = format_approval_question(proposals, [{"kind": "changed_value", "message": "event_date: 2027-02-15 -> 2027-02-20"}])
        self.assertIn("Wedding: event_date 2027-02-15 → 2027-02-20", text)
        self.assertIn("[changed_value]", text)

    def test_handle_message_returns_error_reply_on_exception(self):
        conn = MagicMock()
        cur = MagicMock()
        # 1st fetchone: _load_member; 2nd fetchone: log_message(user); 3rd: get_chat_state; 4th: log_message(bot)
        cur.fetchone.side_effect = [
            {"id": "m1", "wedding_id": "w1", "name": "Rajeev", "role": "admin", "can_approve": True},
            {"id": "msg1", "wedding_id": "w1", "chat_id": "c1", "member_id": "m1", "role": "user", "text": "boom"},
            None,
            {"id": "msg2", "wedding_id": "w1", "chat_id": "c1", "member_id": None, "role": "bot", "text": ERROR_REPLY},
        ]
        conn.cursor.return_value.__enter__.return_value = cur

        brain = MagicMock()
        brain.classify_and_extract_many.side_effect = RuntimeError("API down")

        reply = handle_message(conn, "c1", "m1", "boom", brain=brain, mouth=MagicMock())
        self.assertEqual(reply, ERROR_REPLY)

    def test_non_approver_yes_keeps_pending_and_blocks_commit(self):
        conn = MagicMock()
        cur = MagicMock()
        future = datetime.now(timezone.utc) + timedelta(hours=12)
        cur.fetchone.side_effect = [
            {"id": "m_anju", "wedding_id": "w1", "name": "Anju", "role": "member", "can_approve": False},
            {"id": "msg1", "wedding_id": "w1", "chat_id": "c1", "member_id": "m_anju", "role": "user", "text": "yes"},
            {
                "chat_id": "c1",
                "wedding_id": "w1",
                "member_id": "m_anju",
                "pending": {"type": "approval", "proposal": {"command": "create_event", "args": {"name": "Haldi"}}, "findings": []},
                "pending_expires_at": future,
                "updated_at": future,
            },
            {"id": "msg2", "wedding_id": "w1", "chat_id": "c1", "member_id": None, "role": "bot", "text": "..."},
        ]
        conn.cursor.return_value.__enter__.return_value = cur

        reply = handle_message(conn, "c1", "m_anju", "yes", brain=MagicMock(), mouth=MagicMock())
        self.assertIn("Only an approver", reply)

    def test_new_update_while_approval_pending_protects_old_approval(self):
        conn = MagicMock()
        cur = MagicMock()
        future = datetime.now(timezone.utc) + timedelta(hours=12)
        cur.fetchone.side_effect = [
            {"id": "m1", "wedding_id": "w1", "name": "Rajeev", "role": "admin", "can_approve": True},
            {"id": "msg1", "wedding_id": "w1", "chat_id": "c1", "member_id": "m1", "role": "user", "text": "add sangeet"},
            {
                "chat_id": "c1",
                "wedding_id": "w1",
                "member_id": "m1",
                "pending": {"type": "approval", "proposal": {"command": "create_event", "args": {"name": "Haldi"}}, "findings": []},
                "pending_expires_at": future,
                "updated_at": future,
            },
            {"id": "msg2", "wedding_id": "w1", "chat_id": "c1", "member_id": None, "role": "bot", "text": "..."},
        ]
        cur.fetchall.return_value = []
        conn.cursor.return_value.__enter__.return_value = cur

        brain = MagicMock()
        brain.classify_and_extract_many.return_value = [
            BrainCommand("UPDATE", "create_event", {"name": "Sangeet"})
        ]
        reply = handle_message(conn, "c1", "m1", "add sangeet", brain=brain, mouth=MagicMock())
        self.assertIn("A change is still waiting for approval", reply)
        self.assertIn("Haldi", reply)


if __name__ == "__main__":
    unittest.main()
