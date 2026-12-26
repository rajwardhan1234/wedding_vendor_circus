"""Unit tests for Eye (named queries)."""

import unittest
from decimal import Decimal
from unittest.mock import MagicMock
from src.eye import Eye


class TestEye(unittest.TestCase):
    def test_vendor_balance_serializes_decimals(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchall.return_value = [
            {
                "vendor_id": "v1",
                "vendor_name": "Royal Decorators",
                "quote_amount": Decimal("150000.00"),
                "quote_type": "total",
                "confirmed_paid": Decimal("50000.00"),
                "unverified_paid": Decimal("50000.00"),
                "remaining": Decimal("100000.00"),
            }
        ]
        conn.cursor.return_value.__enter__.return_value = cur

        eye = Eye(conn)
        res = eye.run_query("w1", "vendor_balance", {"vendor_name": "Royal Decorators"})
        self.assertEqual(res["query"], "vendor_balance")
        self.assertEqual(res["rows"][0]["confirmed_paid"], 50000.0)
        self.assertEqual(res["rows"][0]["remaining"], 100000.0)

    def test_unknown_query_raises(self):
        eye = Eye(MagicMock())
        with self.assertRaises(ValueError):
            eye.run_query("w1", "nonexistent_query")


if __name__ == "__main__":
    unittest.main()
