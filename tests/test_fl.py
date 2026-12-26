"""Unit tests for FL (Frontal Lobe)."""

import unittest
from unittest.mock import MagicMock
from src.fl import FL


class TestFL(unittest.TestCase):
    def _mock_conn(self, fetchone_vals=None, fetchall_val=None):
        conn = MagicMock()
        cur = MagicMock()
        if fetchone_vals is not None:
            cur.fetchone.side_effect = fetchone_vals
        cur.fetchall.return_value = fetchall_val or []
        conn.cursor.return_value.__enter__.return_value = cur
        return conn

    def test_flag_for_fl_returns_needs_review(self):
        fl = FL(MagicMock())
        findings = fl.check_proposal(
            "w1",
            {
                "command": "flag_for_fl",
                "args": {"reason": "Possible duplicate", "raw_content": "50,000 transfer"},
            },
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "needs_review")

    def test_payment_duplicate_and_budget_overrun(self):
        conn = self._mock_conn(
            fetchone_vals=[
                {"id": "p1"},  # duplicate_reference
                {"budget": 50000, "confirmed_paid": 30000},  # budget_overrun
            ],
            fetchall_val=[
                {"amount": 25000, "status": "confirmed", "paid_on": "2026-12-25", "recorded_on": "2026-12-25", "paid_by": "Rajeev"}
            ],
        )
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {
                "command": "record_payment",
                "args": {"vendor_id": "v1", "amount": 25000, "reference": "UTR1", "paid_on": None},
            },
        )
        kinds = {f["kind"] for f in findings}
        self.assertEqual(kinds, {"duplicate_reference", "duplicate_payment", "budget_overrun"})

    def test_event_clash_detected(self):
        conn = self._mock_conn()
        conn.cursor.return_value.__enter__.return_value.fetchall.side_effect = [
            [
                {
                    "id": "e1",
                    "name": "Sangeet",
                    "event_date": "2027-02-14",
                    "start_time": "19:00:00",
                    "end_time": "23:00:00",
                    "venue": "Royal Palace Garden",
                }
            ],
            [],
            [],
        ]
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {
                "command": "create_event",
                "args": {
                    "name": "Mehendi",
                    "event_date": "2027-02-14",
                    "start_time": "18:00",
                    "end_time": "20:00",
                    "venue": "Royal Palace Garden",
                },
            },
        )
        self.assertIn("event_clash", [f["kind"] for f in findings])

    def test_event_different_venue_overlap_is_info(self):
        conn = self._mock_conn()
        conn.cursor.return_value.__enter__.return_value.fetchall.side_effect = [
            [
                {
                    "id": "e1",
                    "name": "Sangeet",
                    "event_date": "2027-02-14",
                    "start_time": "19:00:00",
                    "end_time": "23:00:00",
                    "venue": "Royal Palace Garden",
                }
            ],
            [],
            [],
        ]
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {
                "command": "create_event",
                "args": {
                    "name": "Cocktail",
                    "event_date": "2027-02-14",
                    "start_time": "20:00",
                    "end_time": "22:00",
                    "venue": "Farmhouse",
                },
            },
        )
        self.assertIn("event_overlap_info", [f["kind"] for f in findings])

    def test_vendor_curfew_conflict_detected(self):
        conn = self._mock_conn(
            fetchone_vals=[{"id": "e1", "name": "Sangeet", "start_time": "19:00:00", "end_time": "00:00:00", "guests_max": 400}]
        )
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {
                "command": "create_vendor",
                "args": {"name": "DJ Beats", "curfew_time": "22:00", "events": ["Sangeet"]},
            },
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "curfew_conflict")

    def test_vendor_capacity_only_checks_linked_events_or_unchecked(self):
        conn = self._mock_conn(fetchall_val=[])
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {"command": "create_vendor", "args": {"name": "Band", "guest_cap": 200}},
        )
        self.assertEqual([f["kind"] for f in findings], ["capacity_unchecked"])

    def test_query_conflicts_vendor_list_and_payment_history(self):
        fl = FL(MagicMock())
        v_findings = fl.check_query_conflicts(
            "w1",
            {
                "query": "vendor_list",
                "rows": [
                    {"name": "Royal Tent House", "quote_amount": 75000.0, "is_written": False, "hold_expires_at": None}
                ],
            },
        )
        self.assertEqual([f["kind"] for f in v_findings], ["verbal_quote"])

        p_findings = fl.check_query_conflicts(
            "w1",
            {
                "query": "payment_history",
                "rows": [
                    {"vendor_name": "Royal Decorators", "amount": 50000.0, "status": "unverified"}
                ],
            },
        )
        self.assertEqual([f["kind"] for f in p_findings], ["unverified_payment"])

    def test_changed_value_finding_for_non_empty_old(self):
        conn = self._mock_conn(fetchall_val=[])
        fl = FL(conn)
        findings = fl.check_proposal(
            "w1",
            {
                "command": "update_event",
                "args": {"name": "Wedding"},
                "changes": [{"field": "event_date", "old": "2027-02-15", "new": "2027-02-20"}],
            },
        )
        self.assertEqual([f["kind"] for f in findings], ["changed_value"])


if __name__ == "__main__":
    unittest.main()
