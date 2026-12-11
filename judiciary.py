"""
Judiciary Module (Hybrid: Rules from Obs + LLM Judgement via Qwen3-1.7B)
Standalone module: evaluates open `conflicts`, decides if HITL approval is needed,
and frames polite, non-accusatory questions / Hinglish vendor drafts.
"""

import json
import os
from typing import Any, Dict, List

import psycopg2
import requests

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)

SYSTEM_PROMPT = """You are Judiciary for an Indian wedding vendor tracker.
You receive a list of open conflicts detected by Obs.
For each conflict, return a JSON object with a single key "verdicts" containing a list of objects:
{
  "conflict_id": "<uuid>",
  "needs_hitl": true or false,
  "action_type": "confirm_payment" | "send_vendor_message" | "resolve_conflict" | "none",
  "family_question": "Polite, non-accusatory question to ask the family",
  "suggested_hinglish_msg": "Optional polite Hinglish message for the vendor, or empty string"
}
Rules:
- Never accuse any family member of making a mistake.
- Payment disputes, expiring holds, and missing vendor replies ALWAYS have needs_hitl = true.
- Output ONLY valid JSON."""


def get_open_conflicts(family_id: str) -> List[Dict[str, Any]]:
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, conflict_type, severity, description, related_entities
            FROM conflicts
            WHERE family_id = %s AND status = 'open'
            ORDER BY created_at DESC
            LIMIT 10;
            """,
            (family_id,),
        )
        return [
            {
                "conflict_id": str(r[0]),
                "conflict_type": r[1],
                "severity": r[2],
                "description": r[3],
                "related_entities": r[4],
            }
            for r in cur.fetchall()
        ]


def run_judiciary(family_id: str) -> List[Dict[str, Any]]:
    """Evaluate open conflicts with Qwen3-1.7B and return structured HITL verdicts."""
    conflicts = get_open_conflicts(family_id)
    if not conflicts:
        return []

    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(conflicts, ensure_ascii=False)},
            ],
            "format": "json",
            "think": False,
            "stream": False,
        },
        timeout=120,
    )
    resp.raise_for_status()
    content = resp.json().get("message", {}).get("content", "{}")
    parsed = json.loads(content)
    return parsed.get("verdicts", [])
