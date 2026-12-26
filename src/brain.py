"""Brain: LLM-backed command classifier and argument extractor (Gemma 4 31B via API)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from typing import Any
from src.db import get_env_var

BRAIN_SYSTEM_PROMPT = """You are Brain, the command classifier and argument extractor for a wedding-management assistant.
Your ONLY job is to read the user's message (and recent chat turns for context) and output ONE JSON object representing a single command with typed arguments.

RULES:
1. Output valid JSON ONLY. No markdown, no explanations, no extra text.
2. Never invent or guess missing values. Use null for any unknown field (never 0 or "").
3. Never compute totals, balances, or conflict checks.
4. Money is in INR (number). Dates are "YYYY-MM-DD". Times are "HH:MM" (24-hour). Convert relative dates like "yesterday" or "within two days" using TODAY'S DATE provided in the system prompt.
5. For a single or approximate guest count (e.g., "Around 100 guests"), set BOTH guests_min and guests_max to that number (100).
6. Use quote_type "per_hour" ONLY when quote_amount itself is a rate per single hour (e.g., "₹6,000/hr"). A flat package for N hours (e.g., "₹40,000 for 6 hours") is "total", with extra-hour rates in notes.
7. Use canonical event names: "Haldi", "Mehendi", "Sangeet", "Wedding", "Reception" (never "Ceremony" or "wedding ceremony" for the main Wedding event). If a message introduces the wedding (city/venue/date) AND guest count, emit both "update_wedding" and "create_event" for "Wedding".
8. Every item in "commands" MUST be a JSON object with "route", "command", and "args" (a JSON object).
9. Classify every request into exactly one route: "UPDATE", "QUERY", or "CHAT".

OUTPUT SCHEMA:
{
  "commands": [
    {
      "route": "UPDATE" | "QUERY" | "CHAT",
      "command": "<command_name>",
      "args": { ... }
    }
  ]
}
(Output 1 command when the message has 1 action; output multiple atomic commands in order when a message contains multiple distinct facts, e.g. a vendor quote + a payment + a conflict flag.)

ALLOWED "UPDATE" COMMANDS:
- "update_wedding": { "name": str|null, "wedding_date": str|null, "venue": str|null, "city": str|null }
- "create_event": { "name": str, "event_date": str|null, "start_time": str|null, "end_time": str|null, "venue": str|null, "guests_min": int|null, "guests_max": int|null, "status": "planned"|"confirmed"|"cancelled"|null }
- "update_event": { "name": str, "event_date": str|null, "start_time": str|null, "end_time": str|null, "venue": str|null, "guests_min": int|null, "guests_max": int|null, "status": "planned"|"confirmed"|"cancelled"|null }
- "merge_events": { "keep_name": str, "remove_name": str }
- "create_vendor": { "name": str, "category": str|null, "quote_amount": number|null, "quote_type": "per_plate"|"total"|"per_hour"|null, "is_written": bool|null, "guest_cap": int|null, "budget": number|null, "booking_status": "inquiry"|"held"|"booked"|"cancelled"|null, "hold_expires_at": str|null, "events": [str]|null, "curfew_time": str|null, "notes": str|null }
- "update_vendor": { "name": str, "category": str|null, "quote_amount": number|null, "quote_type": "per_plate"|"total"|"per_hour"|null, "is_written": bool|null, "guest_cap": int|null, "budget": number|null, "booking_status": "inquiry"|"held"|"booked"|"cancelled"|null, "hold_expires_at": str|null, "events": [str]|null, "curfew_time": str|null, "notes": str|null }
- "link_event_vendor": { "event_name": str, "vendor_name": str }
- "record_payment": { "vendor_name": str, "amount": number, "paid_by_name": str|null, "method": "UPI"|"cash"|"bank"|null, "reference": str|null, "paid_on": str|null }
- "confirm_payment": { "vendor_name": str, "amount": number|null, "payment_id": str|null, "reference": str|null }
- "flag_for_fl": { "reason": str, "raw_content": str }  (Use when wedding details are unclear, conflicting, or need investigation—never treat as small_talk.)

ALLOWED "QUERY" COMMANDS:
- "vendor_balance": { "vendor_name": str|null }
- "event_schedule": { "event_name": str|null, "event_date": str|null }
- "vendor_list": { "category": str|null, "booking_status": str|null }
- "payment_history": { "vendor_name": str|null }
- "wedding_summary": {}

ALLOWED "CHAT" COMMANDS:
- "small_talk": { "intent": "greeting"|"thanks" }
"""

ALLOWED_COMMANDS: dict[str, set[str]] = {
    "UPDATE": {
        "update_wedding",
        "create_event",
        "update_event",
        "merge_events",
        "create_vendor",
        "update_vendor",
        "link_event_vendor",
        "record_payment",
        "confirm_payment",
        "flag_for_fl",
    },
    "QUERY": {
        "vendor_balance",
        "event_schedule",
        "vendor_list",
        "payment_history",
        "wedding_summary",
    },
    "CHAT": {
        "small_talk",
    },
}


@dataclass(frozen=True)
class BrainCommand:
    """Validated command produced by Brain."""

    route: str
    command: str
    args: dict[str, Any]


def _validate_command_obj(data: dict[str, Any]) -> BrainCommand:
    if not isinstance(data, dict):
        raise ValueError("Command item must be a JSON object")

    route = data.get("route")
    command = data.get("command")
    args = data.get("args")

    if route not in ALLOWED_COMMANDS:
        raise ValueError(f"Invalid route: {route!r}")
    if command not in ALLOWED_COMMANDS[route]:
        raise ValueError(f"Invalid command {command!r} for route {route!r}")
    if not isinstance(args, dict):
        raise ValueError("Brain 'args' must be a JSON object")

    return BrainCommand(route=route, command=command, args=args)


def parse_brain_commands(raw_text: str) -> list[BrainCommand]:
    """Parse and validate raw LLM JSON output into a list of BrainCommands."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Brain output must be a JSON object")

    if "commands" in data:
        cmds = data["commands"]
        if not isinstance(cmds, list) or not cmds:
            raise ValueError("Brain 'commands' must be a non-empty list")
        return [_validate_command_obj(item) for item in cmds]

    return [_validate_command_obj(data)]


def parse_brain_response(raw_text: str) -> BrainCommand:
    """Parse and validate raw LLM JSON output into the primary BrainCommand."""
    return parse_brain_commands(raw_text)[0]


class Brain:
    """Calls an OpenAI-compatible API for Gemma 4 31B to classify & extract commands."""

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
    ):
        self.api_url = api_url or get_env_var(
            "BRAIN_API_URL", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        )
        self.api_key = api_key if api_key is not None else (get_env_var("BRAIN_API_KEY", "") or "")
        self.model = model or get_env_var("BRAIN_MODEL", "gemini-3.5-flash-lite")

    def classify_and_extract_many(
        self,
        message_text: str,
        recent_turns: list[dict[str, Any]] | None = None,
        context: dict[str, Any] | None = None,
    ) -> list[BrainCommand]:
        """Send message + recent turns to the Brain API and return a list of BrainCommands."""
        if not self.api_key:
            raise RuntimeError("BRAIN_API_KEY is not set")

        system_prompt = f"{BRAIN_SYSTEM_PROMPT}\nTODAY'S DATE: {date.today().isoformat()}"
        if context:
            sender_name = context.get("sender_name") or "Unknown"
            events = ", ".join(context.get("events") or []) or "none"
            vendors = ", ".join(context.get("vendors") or []) or "none"
            members = ", ".join(context.get("members") or []) or "none"
            system_prompt += (
                f"\nSENDER: {sender_name}. KNOWN EVENTS: {events}. "
                f"KNOWN VENDORS: {vendors}. KNOWN MEMBERS: {members}.\n"
                "Use these exact spellings when the message refers to something that exists.\n"
                "Unless another member is named, the sender is the person who paid."
            )
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for turn in recent_turns or []:
            role = "assistant" if turn.get("role") == "bot" else "user"
            messages.append({"role": role, "content": str(turn.get("text", ""))})
        messages.append({"role": "user", "content": message_text})

        payload = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                raw_content = body["choices"][0]["message"]["content"]
                return parse_brain_commands(raw_content)
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code not in (429, 503) or attempt == 2:
                    raise
            except (TimeoutError, urllib.error.URLError) as exc:
                last_exc = exc
                if attempt == 2:
                    raise
            time.sleep(1.5 * (attempt + 1))

        raise last_exc  # pragma: no cover

    def classify_and_extract(
        self,
        message_text: str,
        recent_turns: list[dict[str, Any]] | None = None,
        context: dict[str, Any] | None = None,
    ) -> BrainCommand:
        """Send message + recent turns to the Brain API and return the primary BrainCommand."""
        return self.classify_and_extract_many(message_text, recent_turns, context=context)[0]
