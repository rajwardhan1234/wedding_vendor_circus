"""Unit tests for Hand."""

import unittest
from unittest.mock import MagicMock
from src.hand import Hand, NeedsInput, clean_args, parse_date_text


class TestHand(unittest.TestCase):
    def test_build_proposal_rejects_zero_amount(self):
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"yr": 2027}
        hand = Hand(conn)
        with self.assertRaises(NeedsInput) as ctx:
            hand.build_proposal("w1", "record_payment", {"vendor_name": "Gulmohar", "amount": 0})
        self.assertEqual(ctx.exception.field, "amount")

    def test_clean_args_dates_times_enums_and_guests(self):
        self.assertEqual(parse_date_text("13 Feb", default_year=2027), "2027-02-13")
        cleaned = clean_args("create_event", {"name": "Haldi", "event_date": "13 Feb", "start_time": "10:00"}, default_year=2027)
        self.assertEqual(cleaned["event_date"], "2027-02-13")

        with self.assertRaises(NeedsInput) as ctx_date:
            clean_args("create_event", {"name": "Haldi", "event_date": "not-a-date"})
        self.assertEqual(ctx_date.exception.field, "event_date")

        with self.assertRaises(NeedsInput) as ctx_time:
            clean_args("create_event", {"name": "Haldi", "start_time": "25:99"})
        self.assertEqual(ctx_time.exception.field, "start_time")

        with self.assertRaises(NeedsInput) as ctx_enum:
            clean_args("create_vendor", {"name": "DJ", "quote_type": "weekly"})
        self.assertEqual(ctx_enum.exception.field, "quote_type")

        with self.assertRaises(NeedsInput) as ctx_guests:
            clean_args("create_event", {"name": "Haldi", "guests_min": 450, "guests_max": 400})
        self.assertEqual(ctx_guests.exception.field, "guests_max")

    def test_unknown_vendor_raises_needs_input_with_existing_list(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.side_effect = [{"yr": 2027}, None]
        cur.fetchall.return_value = [{"name": "Annapurna"}, {"name": "Gulmohar"}]
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        with self.assertRaises(NeedsInput) as ctx:
            hand.build_proposal("w1", "record_payment", {"vendor_name": "Unknown", "amount": 500})
        self.assertEqual(ctx.exception.field, "vendor_name")
        self.assertIn("Annapurna, Gulmohar", ctx.exception.prompt)

    def test_commit_rejects_member_without_approval_permission(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.return_value = {"can_approve": False}
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        with self.assertRaises(PermissionError):
            hand.commit_proposal("w1", {"command": "create_event", "args": {"name": "Haldi"}}, "m1")

    def test_record_payment_ignores_brain_status_without_reference(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.side_effect = [{"can_approve": True}, {"id": "p1"}, {"id": "l1"}]
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        hand.commit_proposal(
            "w1",
            {
                "command": "record_payment",
                "args": {"vendor_id": "v1", "amount": 5000, "status": "confirmed", "reference": None},
            },
            "m1",
        )
        insert_call_params = cur.execute.call_args_list[1][0][1]
        self.assertEqual(insert_call_params[4], "unverified")

    def test_confirm_payment_moves_unverified_to_confirmed(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.side_effect = [{"can_approve": True}, {"id": "p1"}, {"id": "l1"}]
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        res = hand.commit_proposal(
            "w1",
            {"command": "confirm_payment", "args": {"vendor_id": "v1", "amount": 5000}},
            "m1",
        )
        self.assertEqual(res["entity_id"], "p1")
        self.assertIn("SET status = 'confirmed'", cur.execute.call_args_list[1][0][0])

    def test_record_payment_resolves_paid_by_name_and_raises_needs_input(self):
        conn = MagicMock()
        cur = MagicMock()
        # Vendor found, member 'Anju' found
        cur.fetchone.side_effect = [{"yr": 2027}, {"id": "v1", "name": "Royal Decorators"}, {"id": "m_anju"}]
        conn.cursor.return_value.__enter__.return_value = cur

        hand = Hand(conn)
        prop = hand.build_proposal(
            "w1",
            "record_payment",
            {"vendor_name": "Royal Decorators", "amount": 25000, "paid_by_name": "Anju"},
            sender_member_id="m_rajeev",
        )
        self.assertEqual(prop["args"]["paid_by"], "m_anju")

        # Unknown payer raises NeedsInput
        cur.fetchone.side_effect = [{"yr": 2027}, {"id": "v1", "name": "Royal Decorators"}, None]
        with self.assertRaises(NeedsInput) as ctx:
            hand.build_proposal(
                "w1",
                "record_payment",
                {"vendor_name": "Royal Decorators", "amount": 25000, "paid_by_name": "Chacha"},
                sender_member_id="m_rajeev",
            )
        self.assertEqual(ctx.exception.field, "paid_by_name")

        # Omitted paid_by_name defaults to sender_member_id
        cur.fetchone.side_effect = [{"yr": 2027}, {"id": "v1", "name": "Royal Decorators"}]
        prop_default = hand.build_proposal(
            "w1",
            "record_payment",
            {"vendor_name": "Royal Decorators", "amount": 25000},
            sender_member_id="m_anju",
        )
        self.assertEqual(prop_default["args"]["paid_by"], "m_anju")


if __name__ == "__main__":
    unittest.main()
