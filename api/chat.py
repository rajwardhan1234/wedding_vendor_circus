"""Vercel serverless / HTTP entrypoint for the wedding-management chat assistant."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from typing import Any

from src.db import get_conn
from src.pipeline import handle_message


def process_chat_request(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Validate incoming JSON payload and run handle_message inside a Neon transaction."""
    chat_id = str(payload.get("chat_id") or "").strip()
    member_id = str(payload.get("member_id") or "").strip()
    text = str(payload.get("text") or "").strip()

    if not chat_id or not member_id or not text:
        return 400, {"error": "chat_id, member_id, and text are required"}

    with get_conn() as conn:
        reply = handle_message(conn, chat_id, member_id, text)

    return 200, {"chat_id": chat_id, "reply": reply}


class handler(BaseHTTPRequestHandler):
    """Vercel Python HTTP handler for /api/chat."""

    def do_GET(self) -> None:  # noqa: N802
        self._send_json(200, {"status": "ok", "service": "wedding-assistant"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                self._send_json(400, {"error": "JSON body must be an object"})
                return
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        status, body = process_chat_request(payload)
        self._send_json(status, body)

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)
