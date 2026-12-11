"""
Obs (Observer) - Deterministic Validation & Risk Engine
No LLM required. Runs 4 pure-code/SQL checkers against PostgreSQL
and writes prioritized findings to `conflicts`.
"""

import os
from typing import Any, Dict, List

import psycopg2
from psycopg2.extras import Json

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)


def get_db_conn():
    return psycopg2.connect(DATABASE_URL)


def check_payments(family_id: str) -> List[Dict[str, Any]]:
    """Flag unconfirmed advances and possible duplicate payments (same vendor + amount)."""
    findings: List[Dict[str, Any]] = []
    with get_db_conn() as conn, conn.cursor() as cur:
        # 1. Possible double payments (same vendor, same amount, >= 2 rows)
        cur.execute(
            """
            SELECT v.id, v.name, p.amount, COUNT(*) AS cnt
            FROM payments p
            JOIN vendors v ON v.id = p.vendor_id
            WHERE p.family_id = %s
            GROUP BY v.id, v.name, p.amount
            HAVING COUNT(*) > 1;
            """,
            (family_id,),
        )
        for vendor_id, vendor_name, amount, cnt in cur.fetchall():
            findings.append({
                "conflict_type": "double_payment",
                "severity": "high",
                "description": f"Possible double payment to {vendor_name}: {cnt} entries of ₹{amount:,.0f}.",
                "related_entities": {"vendor_id": str(vendor_id), "amount": float(amount), "count": cnt},
            })

        # 2. Unconfirmed payments
        cur.execute(
            """
            SELECT p.id, v.id, v.name, p.amount
            FROM payments p
            JOIN vendors v ON v.id = p.vendor_id
            WHERE p.family_id = %s AND p.status = 'unconfirmed';
            """,
            (family_id,),
        )
        for pay_id, vendor_id, vendor_name, amount in cur.fetchall():
            findings.append({
                "conflict_type": "unconfirmed_payment",
                "severity": "high",
                "description": f"Unconfirmed payment of ₹{amount:,.0f} to {vendor_name}.",
                "related_entities": {"payment_id": str(pay_id), "vendor_id": str(vendor_id), "amount": float(amount)},
            })
    return findings


def check_headcount(family_id: str) -> List[Dict[str, Any]]:
    """Flag vendors whose current quoted_pax is below the event's expected_guests."""
    findings: List[Dict[str, Any]] = []
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT v.id, v.name, e.name, e.expected_guests, q.quoted_pax
            FROM vendor_quotes q
            JOIN vendors v ON v.id = q.vendor_id
            JOIN events e ON e.id = q.event_id
            WHERE q.family_id = %s
              AND q.is_current = TRUE
              AND q.quoted_pax IS NOT NULL
              AND e.expected_guests IS NOT NULL
              AND e.expected_guests > q.quoted_pax;
            """,
            (family_id,),
        )
        for vendor_id, vendor_name, event_name, expected, quoted in cur.fetchall():
            findings.append({
                "conflict_type": "headcount_mismatch",
                "severity": "high",
                "description": f"{vendor_name} quoted for {quoted} pax, but {event_name} guest list is {expected}.",
                "related_entities": {
                    "vendor_id": str(vendor_id),
                    "event": event_name,
                    "quoted_pax": quoted,
                    "expected_guests": expected,
                },
            })
    return findings


def check_schedule(family_id: str) -> List[Dict[str, Any]]:
    """Flag timing clashes where a vendor's end_time is earlier than the event's end_time."""
    findings: List[Dict[str, Any]] = []
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT v.id, v.name, e.name, e.start_time, e.end_time, q.terms->>'end_time' AS vendor_end
            FROM vendor_quotes q
            JOIN vendors v ON v.id = q.vendor_id
            JOIN events e ON e.id = q.event_id
            WHERE q.family_id = %s
              AND q.is_current = TRUE
              AND q.terms ? 'end_time';
            """,
            (family_id,),
        )
        for vendor_id, vendor_name, event_name, ev_start, ev_end, vendor_end in cur.fetchall():
            # Handle overnight events (ev_end < ev_start means past midnight)
            overnight = ev_end < ev_start if (ev_start and ev_end) else False
            if overnight or (ev_end and vendor_end < ev_end.strftime("%H:%M")):
                findings.append({
                    "conflict_type": "schedule_clash",
                    "severity": "high",
                    "description": f"{vendor_name} booked till {vendor_end}, but {event_name} runs till {ev_end.strftime('%H:%M')}.",
                    "related_entities": {
                        "vendor_id": str(vendor_id),
                        "event": event_name,
                        "vendor_end": vendor_end,
                        "event_end": ev_end.strftime("%H:%M"),
                    },
                })
    return findings


def check_deadlines(family_id: str) -> List[Dict[str, Any]]:
    """Flag overdue/upcoming deadlines (within 3 days) and unwritten verbal quotes."""
    findings: List[Dict[str, Any]] = []
    with get_db_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.id, d.title, d.due_at, v.name
            FROM deadlines d
            LEFT JOIN vendors v ON v.id = d.vendor_id
            WHERE d.family_id = %s
              AND d.status = 'pending'
              AND d.due_at <= NOW() + INTERVAL '3 days';
            """,
            (family_id,),
        )
        for dl_id, title, due_at, vendor_name in cur.fetchall():
            findings.append({
                "conflict_type": "deadline_risk",
                "severity": "high",
                "description": f"Deadline alert ({vendor_name or 'General'}): {title} (due {due_at.strftime('%Y-%m-%d')}).",
                "related_entities": {"deadline_id": str(dl_id), "due_at": due_at.isoformat()},
            })

        cur.execute(
            """
            SELECT v.id, v.name, q.terms->>'note'
            FROM vendor_quotes q
            JOIN vendors v ON v.id = q.vendor_id
            WHERE q.family_id = %s AND q.is_current = TRUE AND q.is_written = FALSE;
            """,
            (family_id,),
        )
        for vendor_id, vendor_name, note in cur.fetchall():
            findings.append({
                "conflict_type": "missing_quote",
                "severity": "medium",
                "description": f"{vendor_name} has no written quote ({note or 'verbal only'}).",
                "related_entities": {"vendor_id": str(vendor_id)},
            })
    return findings


def run_obs(family_id: str, persist: bool = True) -> List[Dict[str, Any]]:
    """Run all 4 deterministic checkers and optionally save findings to `conflicts`."""
    all_findings = (
        check_payments(family_id)
        + check_headcount(family_id)
        + check_schedule(family_id)
        + check_deadlines(family_id)
    )
    if persist and all_findings:
        with get_db_conn() as conn, conn.cursor() as cur:
            for f in all_findings:
                cur.execute(
                    """
                    INSERT INTO conflicts (family_id, conflict_type, severity, description, related_entities, status)
                    VALUES (%s, %s, %s, %s, %s, 'open');
                    """,
                    (family_id, f["conflict_type"], f["severity"], f["description"], Json(f["related_entities"])),
                )
            conn.commit()
    return all_findings
