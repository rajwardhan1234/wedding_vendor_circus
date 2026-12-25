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
                {"id": "p2"},  # duplicate_payment
                {"budget": 50000, "confirmed_paid": 30000},  # budget_overrun
            ]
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
        conn = self._mock_conn(
            fetchall_val=[{"name": "Sangeet", "start_time": "19:00", "end_time": "23:00"}]
        )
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
                },
            },
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "event_clash")

    def test_vendor_curfew_conflict_detected(self):
        conn = self._mock_conn(fetchone_vals=[{"name": "Sangeet", "end_time": "00:00:00"}])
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


if __name__ == "__main__":
    unittest.main()
