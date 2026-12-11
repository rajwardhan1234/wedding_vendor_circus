"""
The Speaker Module
Reads derived state (vendors, payments, conflicts, deadlines) from PostgreSQL
and uses Qwen3-1.7B via Ollama to produce a clear, honest family summary
("Where do we stand?") in plain English/Hinglish.
"""

import json
import os
from typing import Any, Dict

import psycopg2
import requests

from observability import trace_step

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)

SYSTEM_PROMPT = """You are The Speaker for an Indian wedding family tracker.
Given the current snapshot of vendors, payments, open conflicts, and upcoming deadlines:
1. Give a crisp, honest summary of where things stand (confirmed vs pending).
2. Highlight total paid vs unconfirmed/possible double payments without accusing anyone.
3. List top urgent clashes or deadlines first.
Keep it concise, warm, and easy to read on WhatsApp."""


@trace_step("The Speaker")
def get_family_snapshot(family_id: str) -> Dict[str, Any]:
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT name, category, status, priority FROM vendors WHERE family_id = %s ORDER BY priority DESC;",
            (family_id,),
        )
        vendors = [{"name": r[0], "category": r[1], "status": r[2], "priority": r[3]} for r in cur.fetchall()]

        cur.execute(
            """
            SELECT v.name, p.amount, p.status
            FROM payments p
            JOIN vendors v ON v.id = p.vendor_id
            WHERE p.family_id = %s;
            """,
            (family_id,),
        )
        payments = [{"vendor": r[0], "amount": float(r[1]), "status": r[2]} for r in cur.fetchall()]

        cur.execute(
            "SELECT conflict_type, severity, description FROM conflicts WHERE family_id = %s AND status = 'open';",
            (family_id,),
        )
        conflicts = [{"type": r[0], "severity": r[1], "description": r[2]} for r in cur.fetchall()]

        cur.execute(
            "SELECT title, due_at FROM deadlines WHERE family_id = %s AND status = 'pending' ORDER BY due_at ASC;",
            (family_id,),
        )
        deadlines = [{"title": r[0], "due_at": r[1].strftime("%Y-%m-%d")} for r in cur.fetchall()]

    return {"vendors": vendors, "payments": payments, "conflicts": conflicts, "deadlines": deadlines}


@trace_step("The Speaker")
def speak_status(family_id: str, question: str = "Where do we stand?") -> str:
    """Answer a family question using the current DB snapshot."""
    snapshot = get_family_snapshot(family_id)
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Question: {question}\n\nSnapshot:\n{json.dumps(snapshot, ensure_ascii=False)}"},
            ],
            "think": False,
            "stream": False,
        },
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json().get("message", {}).get("content", "")
