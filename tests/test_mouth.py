"""Unit tests for Mouth (gpt oss 20b phraser)."""

import io
import json
import unittest
from unittest.mock import patch
from src.mouth import Mouth


class TestMouth(unittest.TestCase):
    def test_phrase_query_result_calls_api(self):
        fake_response = {
            "choices": [
                {
                    "message": {
                        "content": "Royal Decorators has ₹50,000 confirmed paid and ₹1,00,000 remaining. Note: ₹50,000 is still unverified."
                    }
                }
            ]
        }
        mock_resp = io.BytesIO(json.dumps(fake_response).encode("utf-8"))
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = lambda s, *a: None

        mouth = Mouth(api_url="https://example.com/v1/chat/completions", api_key="test-key")
        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            reply = mouth.phrase_query_result(
                "How much left for Royal Decorators?",
                {"query": "vendor_balance", "rows": [{"vendor_name": "Royal Decorators", "confirmed_paid": 50000.0, "remaining": 100000.0}]},
                [{"kind": "unverified_payment", "message": "Royal Decorators has 50000.0 INR in unverified payments."}],
            )

        self.assertTrue(mock_open.called)
        self.assertIn("50,000", reply)


if __name__ == "__main__":
    unittest.main()
