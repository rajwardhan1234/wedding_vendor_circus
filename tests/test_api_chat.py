"""Unit tests for api/chat.py (Vercel HTTP endpoint)."""

import unittest
from unittest.mock import MagicMock, patch

from api.chat import process_chat_request


class TestApiChat(unittest.TestCase):
    def test_missing_fields_returns_400(self):
        status, body = process_chat_request({"chat_id": "c1", "text": "hi"})
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_valid_payload_calls_handle_message_and_returns_200(self):
        mock_conn = MagicMock()
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_conn
        mock_cm.__exit__.return_value = None

        with patch("api.chat.get_conn", return_value=mock_cm), patch(
            "api.chat.handle_message", return_value="Hello!"
        ) as mock_hm:
            status, body = process_chat_request(
                {"chat_id": "c1", "member_id": "m1", "text": "hi"}
            )

        self.assertEqual(status, 200)
        self.assertEqual(body, {"chat_id": "c1", "reply": "Hello!"})
        mock_hm.assert_called_once_with(mock_conn, "c1", "m1", "hi")


if __name__ == "__main__":
    unittest.main()
