"""Unit tests for Brain (Gemma 4 31B command classifier & extractor)."""

import io
import json
import unittest
from unittest.mock import patch
from src.brain import Brain, parse_brain_response


class TestBrain(unittest.TestCase):
    def test_parse_valid_update_command(self):
        raw = json.dumps(
            {
                "route": "UPDATE",
                "command": "record_payment",
                "args": {
                    "vendor_name": "Gulmohar Decor",
                    "amount": 25000,
                    "method": "UPI",
                    "reference": "UTR123",
                    "paid_on": None,
                },
            }
        )
        cmd = parse_brain_response(raw)
        self.assertEqual(cmd.route, "UPDATE")
        self.assertEqual(cmd.command, "record_payment")
        self.assertEqual(cmd.args["amount"], 25000)

    def test_parse_valid_chat_small_talk_with_markdown_fences(self):
        raw = '```json\n{"route":"CHAT","command":"small_talk","args":{"intent":"greeting"}}\n```'
        cmd = parse_brain_response(raw)
        self.assertEqual(cmd.route, "CHAT")
        self.assertEqual(cmd.command, "small_talk")
        self.assertEqual(cmd.args["intent"], "greeting")

    def test_parse_rejects_invalid_route_or_command(self):
        with self.assertRaises(ValueError):
            parse_brain_response('{"route":"DELETE","command":"drop_all","args":{}}')
        with self.assertRaises(ValueError):
            parse_brain_response('{"route":"QUERY","command":"record_payment","args":{}}')

    def test_classify_and_extract_calls_api(self):
        fake_response = {
            "choices": [
                {
                    "message": {
                        "content": '{"route":"QUERY","command":"vendor_balance","args":{"vendor_name":"Gulmohar Decor"}}'
                    }
                }
            ]
        }
        mock_resp = io.BytesIO(json.dumps(fake_response).encode("utf-8"))
        brain = Brain(api_url="https://example.com/v1/chat/completions", api_key="test-key")

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = lambda s, *a: None
            cmd = brain.classify_and_extract("how much left for Gulmohar?")

        self.assertTrue(mock_open.called)
        self.assertEqual(cmd.route, "QUERY")
        self.assertEqual(cmd.command, "vendor_balance")
        self.assertEqual(cmd.args["vendor_name"], "Gulmohar Decor")

    def test_context_is_appended_to_system_prompt(self):
        fake_response = {
            "choices": [{"message": {"content": '{"commands":[{"route":"CHAT","command":"small_talk","args":{"intent":"greeting"}}]}'}}]
        }
        mock_resp = io.BytesIO(json.dumps(fake_response).encode("utf-8"))
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = lambda s, *a: None
        brain = Brain(api_url="https://example.com/v1/chat/completions", api_key="test-key")

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            brain.classify_and_extract_many(
                "hi",
                context={"sender_name": "Anju", "events": ["Haldi"], "vendors": ["Royal Decorators"], "members": ["Anju", "Rajeev"]},
            )
        sent_payload = json.loads(mock_open.call_args[0][0].data.decode("utf-8"))
        sys_msg = sent_payload["messages"][0]["content"]
        self.assertIn("SENDER: Anju.", sys_msg)
        self.assertIn("KNOWN EVENTS: Haldi.", sys_msg)
        self.assertIn("KNOWN VENDORS: Royal Decorators.", sys_msg)
        self.assertIn("KNOWN MEMBERS: Anju, Rajeev.", sys_msg)

    def test_retries_on_transient_timeout(self):
        fake_response = {
            "choices": [{"message": {"content": '{"commands":[{"route":"CHAT","command":"small_talk","args":{"intent":"greeting"}}]}'}}]
        }
        mock_resp = io.BytesIO(json.dumps(fake_response).encode("utf-8"))
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = lambda s, *a: None
        brain = Brain(api_url="https://example.com/v1/chat/completions", api_key="test-key")

        with patch("time.sleep"), patch(
            "urllib.request.urlopen", side_effect=[TimeoutError("timeout"), mock_resp]
        ) as mock_open:
            cmd = brain.classify_and_extract("hi")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(cmd.route, "CHAT")


if __name__ == "__main__":
    unittest.main()
