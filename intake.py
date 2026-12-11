"""
Intake Module (Parser + Router)
Classifies incoming family/vendor messages as:
- 'question' -> Fast Path to The Speaker
- 'update'   -> Legislature -> Obs -> The Speaker
"""

import json
import os
from typing import Any, Dict, Optional

import requests

from legislature import run_legislature
from observability import trace_step
from obs import run_obs
from speaker import speak_status

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")

ROUTER_PROMPT = """You are the Router for an Indian wedding vendor tracker.
Classify the user's message as either "question" or "update".
- "question": asking for status, balances, deadlines, or "where do we stand?"
- "update": reporting a quote, payment, guest count, date/time, or vendor message.
Return ONLY valid JSON: {"route": "question" | "update"}"""


@trace_step("Intake")
def classify_route(message_text: str) -> str:
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": ROUTER_PROMPT},
                {"role": "user", "content": message_text},
            ],
            "format": "json",
            "think": False,
            "stream": False,
        },
        timeout=60,
    )
    resp.raise_for_status()
    route = json.loads(resp.json().get("message", {}).get("content", "{}")).get("route", "question")
    return route if route in ("question", "update") else "question"


@trace_step("Intake")
def handle_message(
    family_id: str,
    sender_name: str,
    message_text: str,
    vendor_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Main entry point: routes message to Speaker (fast path) or Legislature -> Obs -> Speaker."""
    route = classify_route(message_text)
    if route == "question":
        reply = speak_status(family_id, question=message_text)
        return {"route": "question", "reply": reply}

    leg_results = run_legislature(family_id, sender_name, message_text, vendor_id=vendor_id)
    new_conflicts = run_obs(family_id, persist=True)
    reply = speak_status(
        family_id,
        question=f"Update received from {sender_name}: '{message_text}'. Summarize current status and any alerts.",
    )
    return {
        "route": "update",
        "legislature_actions": leg_results,
        "conflicts_found": len(new_conflicts),
        "reply": reply,
    }
