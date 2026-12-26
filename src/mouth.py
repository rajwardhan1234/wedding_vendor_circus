"""Mouth: LLM-backed response phraser (gpt oss 20b via API). No new numbers."""

from __future__ import annotations

import json
import urllib.request
from typing import Any
from src.db import get_env_var

MOUTH_SYSTEM_PROMPT = """You are Mouth, the friendly wedding-planning assistant voice.
Your ONLY job is to phrase the provided query results and conflict findings (or reply to simple greetings/thanks) in clear, concise, natural language.

STRICT RULES:
1. NEVER invent, estimate, recalculate, or introduce ANY new numbers, dates, amounts, or vendor names not present in the provided JSON payload.
2. Always mention any conflict findings from FL clearly so the family is aware.
3. Keep replies concise and helpful.
"""


class Mouth:
    """Calls an OpenAI-compatible API for gpt oss 20b to phrase Eye+FL results or small talk."""

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
    ):
        self.api_url = api_url or get_env_var(
            "MOUTH_API_URL", "https://api.groq.com/openai/v1/chat/completions"
        )
        self.api_key = api_key if api_key is not None else (get_env_var("MOUTH_API_KEY", "") or "")
        self.model = model or get_env_var("MOUTH_MODEL", "openai/gpt-oss-20b")

    def phrase_query_result(
        self,
        user_question: str,
        eye_result: dict[str, Any],
        fl_findings: list[dict[str, str]],
    ) -> str:
        """Phrase Eye's numbers + FL's conflicts into a natural response."""
        payload_data = {
            "user_question": user_question,
            "data": eye_result,
            "conflicts": fl_findings,
        }
        return self._call_llm(json.dumps(payload_data))

    def phrase_small_talk(self, intent: str) -> str:
        """Reply briefly to greeting/thanks."""
        return self._call_llm(json.dumps({"small_talk_intent": intent}))

    def _call_llm(self, user_content: str) -> str:
        if not self.api_key:
            raise RuntimeError("MOUTH_API_KEY is not set")

        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": MOUTH_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                "temperature": 0.2,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "weds-assistant/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))

        return body["choices"][0]["message"]["content"].strip()
