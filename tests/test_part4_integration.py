"""Integration tests for Part 4 (Eye + FL query conflicts + Mouth) & duplicate payment resolution on Neon."""

import io
import json
import unittest
from unittest.mock import patch
from src.db import get_conn
from src.eye import Eye
from src.fl import FL
from src.hand import Hand
from src.mouth import Mouth


class TestPart4Integration(unittest.TestCase):
    def setUp(self):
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

    def test_eye_fl_mouth_and_duplicate_payment_resolution(self):
        with get_conn() as conn:
            hand = Hand(conn)
            fl = FL(conn)
            eye = Eye(conn)

            # 1. Create vendor + confirmed payment + unverified duplicate payment
            v_prop = hand.build_proposal(
                self.wedding_id,
                "create_vendor",
                {"name": "Royal Decorators", "quote_amount": 150000, "quote_type": "total"},
            )
            hand.commit_proposal(self.wedding_id, v_prop, self.admin_id)

            p1 = hand.build_proposal(
                self.wedding_id,
                "record_payment",
                {"vendor_name": "Royal Decorators", "amount": 50000, "reference": "UTR999"},
            )
            hand.commit_proposal(self.wedding_id, p1, self.admin_id)

            p2 = hand.build_proposal(
                self.wedding_id,
                "record_payment",
                {"vendor_name": "Royal Decorators", "amount": 50000},
            )
            # FL detects duplicate payment
            p2_findings = fl.check_proposal(self.wedding_id, p2)
            self.assertTrue(any(f["kind"] == "duplicate_payment" for f in p2_findings))
            p2_commit = hand.commit_proposal(self.wedding_id, p2, self.admin_id)

            # 2. Eye + FL on QUERY path
            q_res = eye.run_query(self.wedding_id, "vendor_balance", {"vendor_name": "Royal Decorators"})
            self.assertEqual(q_res["rows"][0]["confirmed_paid"], 50000.0)
            self.assertEqual(q_res["rows"][0]["unverified_paid"], 50000.0)
            self.assertEqual(q_res["rows"][0]["remaining"], 100000.0)

            q_conflicts = fl.check_query_conflicts(self.wedding_id, q_res)
            self.assertTrue(any(c["kind"] == "unverified_payment" for c in q_conflicts))

            # 3. Mouth phrases the result
            fake_mouth_resp = {
                "choices": [{"message": {"content": "Confirmed paid: 50,000; Remaining: 1,00,000; Unverified: 50,000."}}]
            }
            mock_resp = io.BytesIO(json.dumps(fake_mouth_resp).encode("utf-8"))
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = lambda s, *a: None
            mouth = Mouth(api_url="https://example.com/v1/chat/completions", api_key="test-key")
            with patch("urllib.request.urlopen", return_value=mock_resp):
                text = mouth.phrase_query_result("Balance for Royal Decorators?", q_res, q_conflicts)
            self.assertIn("50,000", text)

            # 4. Resolve duplicate payment as "same" -> reversed, unverified_paid becomes 0
            hand.commit_proposal(
                self.wedding_id,
                {"command": "resolve_duplicate_payment", "args": {"payment_id": p2_commit["entity_id"], "resolution": "same"}},
                self.admin_id,
            )
            q_res_after = eye.run_query(self.wedding_id, "vendor_balance", {"vendor_name": "Royal Decorators"})
            self.assertEqual(q_res_after["rows"][0]["confirmed_paid"], 50000.0)
            self.assertEqual(q_res_after["rows"][0]["unverified_paid"], 0.0)


if __name__ == "__main__":
    unittest.main()
