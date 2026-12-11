"""
HITL (Human-in-the-Loop) Approval Gate
Creates pending approval requests from Judiciary verdicts and lets a family member
approve or reject them before Executor runs anything.
"""

import os
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2.extras import Json

from observability import trace_step

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)


@trace_step("HITL")
def create_approval_requests(family_id: str, verdicts: List[Dict[str, Any]]) -> List[str]:
    """Insert pending approval rows for all Judiciary verdicts with needs_hitl=True."""
    created_ids: List[str] = []
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        for v in verdicts:
            if not v.get("needs_hitl"):
                continue
            cur.execute(
                """
                INSERT INTO approvals (family_id, conflict_id, action_type, proposed_payload, status)
                VALUES (%s, %s, %s, %s, 'pending')
                RETURNING id;
                """,
                (
                    family_id,
                    v.get("conflict_id"),
                    v.get("action_type", "resolve_conflict"),
                    Json({
                        "family_question": v.get("family_question", ""),
                        "suggested_hinglish_msg": v.get("suggested_hinglish_msg", ""),
                    }),
                ),
            )
            created_ids.append(str(cur.fetchone()[0]))
        conn.commit()
    return created_ids


@trace_step("HITL")
def decide_approval(
    approval_id: str, decision: str, decided_by_member_id: Optional[str] = None
) -> Dict[str, Any]:
    """Approve or reject a pending HITL request ('approved' | 'rejected')."""
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE approvals
            SET status = %s, decided_by_member_id = %s, decided_at = NOW()
            WHERE id = %s
            RETURNING id, action_type, proposed_payload, conflict_id;
            """,
            (decision, decided_by_member_id, approval_id),
        )
        row = cur.fetchone()
        conn.commit()
    if not row:
        return {"status": "not_found", "approval_id": approval_id}
    return {
        "approval_id": str(row[0]),
        "action_type": row[1],
        "proposed_payload": row[2],
        "conflict_id": str(row[3]) if row[3] else None,
        "decision": decision,
    }
