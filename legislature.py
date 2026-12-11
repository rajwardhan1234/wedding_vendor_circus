"""
Legislature Module (Priority Manager + Info Manager)
Uses Ollama (qwen3:1.7b) with flat tool-calling to classify incoming claims,
assign priorities, and append immutable events to PostgreSQL.
"""

import hashlib
import json
import os
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2.extras import Json
import requests

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)


def get_db_conn():
    return psycopg2.connect(DATABASE_URL)


def make_idempotency_key(*parts: str) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Flat Tools for Qwen3-1.7B
# ---------------------------------------------------------------------------

def record_claim_and_ledger(
    family_id: str,
    claim_type: str,
    summary: str,
    raw_text: str,
    sender_name: str,
    vendor_id: Optional[str] = None,
    confidence: float = 0.85,
) -> Dict[str, Any]:
    """Record a claim in `claims` and append an immutable event to `activity_ledger`."""
    idem_key = make_idempotency_key(family_id, sender_name, claim_type, raw_text)
    payload = {"summary": summary, "raw_text": raw_text, "sender": sender_name}

    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO claims (family_id, vendor_id, claim_type, extracted_data, confidence, status, idempotency_key)
            VALUES (%s, %s, %s, %s, %s, 'unverified', %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id;
            """,
            (family_id, vendor_id, claim_type, Json(payload), confidence, idem_key),
        )
        row = cur.fetchone()
        claim_id = str(row[0]) if row else None

        ledger_key = make_idempotency_key("ledger", idem_key)
        cur.execute(
            """
            INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload, idempotency_key)
            VALUES (%s, %s, 'claim', %s, 'CLAIM_RECORDED', %s, %s)
            ON CONFLICT (idempotency_key) DO NOTHING;
            """,
            (family_id, sender_name, claim_id, Json(payload), ledger_key),
        )
        conn.commit()
    return {"status": "ok", "claim_id": claim_id, "idempotency_key": idem_key}


def upsert_vendor_quote(
    family_id: str,
    vendor_id: str,
    amount: float,
    rate_type: str,
    quoted_pax: Optional[int] = None,
    is_written: bool = False,
    notes: str = "",
) -> Dict[str, Any]:
    """Add a new vendor quote, mark older quotes non-current, and log to activity_ledger."""
    terms = {"notes": notes}
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE vendor_quotes SET is_current = FALSE WHERE family_id = %s AND vendor_id = %s AND is_current = TRUE;",
            (family_id, vendor_id),
        )
        cur.execute(
            """
            INSERT INTO vendor_quotes (family_id, vendor_id, amount, rate_type, quoted_pax, terms, is_written, is_current)
            VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id;
            """,
            (family_id, vendor_id, amount, rate_type, quoted_pax, Json(terms), is_written),
        )
        quote_id = str(cur.fetchone()[0])

        cur.execute(
            """
            INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload)
            VALUES (%s, 'legislature', 'quote', %s, 'QUOTE_REVISED', %s);
            """,
            (
                family_id,
                quote_id,
                Json({"vendor_id": vendor_id, "amount": amount, "rate_type": rate_type, "quoted_pax": quoted_pax}),
            ),
        )
        conn.commit()
    return {"status": "ok", "quote_id": quote_id}


def set_vendor_priority(family_id: str, vendor_id: str, priority: str, reason: str) -> Dict[str, Any]:
    """Update vendor priority (high, medium, low) and log to activity_ledger."""
    if priority not in ("high", "medium", "low"):
        priority = "medium"
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE vendors SET priority = %s WHERE id = %s AND family_id = %s;",
            (priority, vendor_id, family_id),
        )
        cur.execute(
            """
            INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload)
            VALUES (%s, 'legislature', 'vendor', %s, 'PRIORITY_UPDATED', %s);
            """,
            (family_id, vendor_id, Json({"priority": priority, "reason": reason})),
        )
        conn.commit()
    return {"status": "ok", "vendor_id": vendor_id, "priority": priority}


def create_deadline(
    family_id: str,
    vendor_id: Optional[str],
    title: str,
    due_at: str,
    priority: str = "high",
) -> Dict[str, Any]:
    """Create a deadline/hold reminder and log to activity_ledger."""
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO deadlines (family_id, vendor_id, title, due_at, priority, status)
            VALUES (%s, %s, %s, %s, %s, 'pending')
            RETURNING id;
            """,
            (family_id, vendor_id, title, due_at, priority),
        )
        deadline_id = str(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload)
            VALUES (%s, 'legislature', 'deadline', %s, 'DEADLINE_CREATED', %s);
            """,
            (family_id, deadline_id, Json({"title": title, "due_at": due_at, "priority": priority})),
        )
        conn.commit()
    return {"status": "ok", "deadline_id": deadline_id}


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "record_claim_and_ledger",
            "description": "Record an extracted claim from a family/vendor message and log it to the immutable activity ledger.",
            "parameters": {
                "type": "object",
                "properties": {
                    "family_id": {"type": "string"},
                    "vendor_id": {"type": "string"},
                    "claim_type": {"type": "string", "enum": ["quote", "payment", "schedule", "headcount", "deadline", "status"]},
                    "summary": {"type": "string"},
                    "raw_text": {"type": "string"},
                    "sender_name": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["family_id", "claim_type", "summary", "raw_text", "sender_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_vendor_quote",
            "description": "Store a new or revised vendor quote.",
            "parameters": {
                "type": "object",
                "properties": {
                    "family_id": {"type": "string"},
                    "vendor_id": {"type": "string"},
                    "amount": {"type": "number"},
                    "rate_type": {"type": "string", "enum": ["flat", "per_plate", "per_hand", "per_hour", "verbal"]},
                    "quoted_pax": {"type": "integer"},
                    "is_written": {"type": "boolean"},
                    "notes": {"type": "string"},
                },
                "required": ["family_id", "vendor_id", "amount", "rate_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_vendor_priority",
            "description": "Assign priority (high, medium, low) to a vendor based on urgency or risk.",
            "parameters": {
                "type": "object",
                "properties": {
                    "family_id": {"type": "string"},
                    "vendor_id": {"type": "string"},
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                    "reason": {"type": "string"},
                },
                "required": ["family_id", "vendor_id", "priority", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_deadline",
            "description": "Create a deadline or hold expiry reminder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "family_id": {"type": "string"},
                    "vendor_id": {"type": "string"},
                    "title": {"type": "string"},
                    "due_at": {"type": "string", "description": "ISO-8601 timestamp"},
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["family_id", "title", "due_at"],
            },
        },
    },
]

TOOL_DISPATCH = {
    "record_claim_and_ledger": record_claim_and_ledger,
    "upsert_vendor_quote": upsert_vendor_quote,
    "set_vendor_priority": set_vendor_priority,
    "create_deadline": create_deadline,
}

SYSTEM_PROMPT = """You are Legislature (Priority Manager + Info Manager) for an Indian wedding vendor tracker.
Given a parsed message or claim, call the appropriate tools to:
1. Always record the claim and ledger event first using `record_claim_and_ledger`.
2. If a quote is mentioned, call `upsert_vendor_quote`.
3. If there is a deadline or hold expiry, call `create_deadline`.
4. Set vendor priority (`high` for expiring holds, missing replies, or payment disputes) using `set_vendor_priority`.
Never invent amounts or dates not present in the input."""


def run_legislature(family_id: str, sender_name: str, message_text: str, vendor_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Send a message to Qwen3-1.7B via Ollama and execute any tool calls."""
    user_content = (
        f"family_id: {family_id}\n"
        f"vendor_id: {vendor_id or 'unknown'}\n"
        f"sender_name: {sender_name}\n"
        f"message: {message_text}"
    )
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "tools": TOOLS_SCHEMA,
            "think": False,
            "stream": False,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    tool_calls = data.get("message", {}).get("tool_calls", [])
    results = []
    for tc in tool_calls:
        fn_name = tc["function"]["name"]
        args = tc["function"]["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        fn = TOOL_DISPATCH.get(fn_name)
        if fn:
            results.append({"tool": fn_name, "result": fn(**args)})
    return results
