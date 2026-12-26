"""Unit tests for Gate (deterministic resolver)."""

import unittest
from src.gate import evaluate_gate, format_pick_option_question


class TestGate(unittest.TestCase):
    def test_no_pending_yes_no_returns_nothing_pending(self):
        for word in ("yes", "haan!", "no"):
            res = evaluate_gate(word, None)
            self.assertTrue(res.resolved)
            self.assertEqual(res.decision, "nothing_pending")

    def test_no_pending_regular_message_passes_through(self):
        res = evaluate_gate("Add Haldi on 13 Feb", None)
        self.assertFalse(res.resolved)

    def test_approval_yes_variants_and_punctuation(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        for word in ("yes", "Y", "ok!", "haan", "yes please.", "kar do", "theek hai", "go ahead"):
            res = evaluate_gate(word, pending)
            self.assertTrue(res.resolved, word)
            self.assertEqual(res.decision, "yes")
            self.assertTrue(res.value)

    def test_approval_no_variants(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        for word in ("no", "N", "nahi!", "cancel", "reject", "stop"):
            res = evaluate_gate(word, pending)
            self.assertTrue(res.resolved, word)
            self.assertEqual(res.decision, "no")
            self.assertFalse(res.value)

    def test_approval_partial_yes_with_extra_clause_passes_through(self):
        pending = {"type": "approval", "proposal": {"action": "create"}, "findings": []}
        res = evaluate_gate("yes but change the date", pending)
        self.assertFalse(res.resolved)

    def test_question_pick_option_by_index_text_digits_and_reprompt(self):
        pending = {
            "type": "question",
            "kind": "pick_option",
            "options": ["Feb 13", "Feb 14"],
            "context": {},
        }
        self.assertEqual(evaluate_gate("2", pending).value, "Feb 14")
        self.assertEqual(evaluate_gate("feb 13!", pending).value, "Feb 13")
        res_digits = evaluate_gate("14th is correct", pending)
        self.assertTrue(res_digits.resolved)
        self.assertEqual(res_digits.decision, "answered")
        self.assertEqual(res_digits.value, "Feb 14")

        res_bad = evaluate_gate("maybe later", pending)
        self.assertTrue(res_bad.resolved)
        self.assertEqual(res_bad.decision, "reprompt")
        self.assertEqual(res_bad.value, "Please reply 1 or 2.")

    def test_format_pick_option_question_numbers_options(self):
        txt = format_pick_option_question("Which date?", ["Feb 13", "Feb 14"])
        self.assertIn("1. Feb 13", txt)
        self.assertIn("2. Feb 14", txt)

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

        # New question / update / long message should pass through instead of being trapped as field value
        self.assertFalse(evaluate_gate("what is the total budget?", pending).resolved)
        self.assertFalse(evaluate_gate("show me vendor balances", pending).resolved)
        self.assertFalse(evaluate_gate("Add Florist for 35,000.", pending).resolved)

        # YES_WORDS should reprompt instead of being treated as the field value
        res_yes = evaluate_gate("yes please", pending)
        self.assertTrue(res_yes.resolved)
        self.assertEqual(res_yes.decision, "reprompt")


if __name__ == "__main__":
    unittest.main()
