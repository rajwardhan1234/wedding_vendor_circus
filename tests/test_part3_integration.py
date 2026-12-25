"""Integration tests joining Memory + Gate + Hand + FL against live Neon PostgreSQL."""

import unittest
import uuid
from src.db import get_conn
from src.fl import FL
from src.gate import evaluate_gate
from src.hand import Hand
from src.memory import Memory


class TestPart3Integration(unittest.TestCase):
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

    def test_propose_fl_ask_family_and_commit_with_ledger(self):
        with get_conn() as conn:
            mem = Memory(conn)
            hand = Hand(conn)
            fl = FL(conn)

            # 1. Propose creating a vendor -> FL clean -> Ask family (saved in Memory)
            proposal = hand.build_proposal(
                self.wedding_id,
                "create_vendor",
                {"name": "Royal Decorators", "category": "decor", "quote_amount": 150000, "quote_type": "total", "budget": 150000},
            )
            findings = fl.check_proposal(self.wedding_id, proposal)
            self.assertEqual(findings, [])

            mem.set_pending(
                self.chat_id,
                self.wedding_id,
                {"type": "approval", "proposal": proposal, "findings": findings},
                self.admin_id,
            )

            # 2. Family replies "yes" -> Gate resolves -> Hand commits + Ledger row
            gate_res = evaluate_gate("yes", mem.get_active_pending(self.chat_id))
            self.assertTrue(gate_res.resolved)
            self.assertEqual(gate_res.decision, "yes")

            commit_res = hand.commit_proposal(self.wedding_id, gate_res.pending["proposal"], self.admin_id)
            mem.clear_pending(self.chat_id)

            self.assertEqual(commit_res["entity_type"], "vendor")
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS cnt FROM ledger WHERE id = %s", (commit_res["ledger_id"],))
                self.assertEqual(cur.fetchone()["cnt"], 1)


if __name__ == "__main__":
    unittest.main()
