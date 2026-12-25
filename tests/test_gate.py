"""Unit tests for Gate (deterministic resolver)."""

import unittest
from src.gate import evaluate_gate


class TestGate(unittest.TestCase):
    def test_no_pending_passes_through(self):
        res = evaluate_gate("yes", None)
        self.assertFalse(res.resolved)
        self.assertIsNone(res.decision)

    def test_approval_yes_variants(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        for word in ("yes", "Y", "ok", "Approve", "confirm"):
            res = evaluate_gate(word, pending)
            self.assertTrue(res.resolved, word)
            self.assertEqual(res.decision, "yes")
            self.assertTrue(res.value)

    def test_approval_no_variants(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        for word in ("no", "N", "cancel", "reject"):
            res = evaluate_gate(word, pending)
            self.assertTrue(res.resolved, word)
            self.assertEqual(res.decision, "no")
            self.assertFalse(res.value)

    def test_approval_unrelated_passes_through(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        res = evaluate_gate("how much did we pay Gulmohar?", pending)
        self.assertFalse(res.resolved)

    def test_question_pick_option_by_index_and_text(self):
        pending = {
            "type": "question",
            "kind": "pick_option",
            "options": ["Haldi", "Sangeet"],
            "context": {},
        }
        res_idx = evaluate_gate("2", pending)
        self.assertTrue(res_idx.resolved)
        self.assertEqual(res_idx.decision, "answered")
        self.assertEqual(res_idx.value, "Sangeet")

        res_txt = evaluate_gate("haldi", pending)
        self.assertTrue(res_txt.resolved)
        self.assertEqual(res_txt.value, "Haldi")

        res_bad = evaluate_gate("Reception", pending)
        self.assertFalse(res_bad.resolved)

    def test_question_missing_field(self):
        pending = {
            "type": "question",
            "kind": "missing_field",
            "options": [],
            "context": {"field": "amount"},
        }
        res = evaluate_gate("25000", pending)
        self.assertTrue(res.resolved)
        self.assertEqual(res.decision, "answered")
        self.assertEqual(res.value, "25000")

        res_cancel = evaluate_gate("cancel", pending)
        self.assertTrue(res_cancel.resolved)
        self.assertEqual(res_cancel.decision, "no")


if __name__ == "__main__":
    unittest.main()
