"""Unit tests for Hand."""

import unittest
from unittest.mock import MagicMock
from src.hand import Hand


class TestHand(unittest.TestCase):
    def test_build_proposal_rejects_zero_amount(self):
        hand = Hand(MagicMock())
        with self.assertRaises(ValueError):
            hand.build_proposal("w1", "record_payment", {"vendor_name": "Gulmohar", "amount": 0})

    def test_commit_rejects_member_without_approval_permission(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.return_value = {"can_approve": False}
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        with self.assertRaises(PermissionError):
            hand.commit_proposal("w1", {"command": "create_event", "args": {"name": "Haldi"}}, "m1")


if __name__ == "__main__":
    unittest.main()
