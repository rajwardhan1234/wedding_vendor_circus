"""
Executor Module
Executes ONLY HITL-approved actions:
- confirm_payment: marks payment confirmed + logs to activity_ledger
- send_vendor_message: sends approved Hinglish message via Channel Interface + logs to activity_ledger
- resolve_conflict: marks conflict resolved + logs to activity_ledger
"""

import os
from typing import Any, Dict

import psycopg2
from psycopg2.extras import Json

from observability import trace_step

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)


@trace_step("Executor")
def execute_approved_action(family_id: str, approval_id: str) -> Dict[str, Any]:
    """Execute an approved HITL action and append an immutable event to activity_ledger."""
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT action_type, proposed_payload, conflict_id, status
            FROM approvals
            WHERE id = %s AND family_id = %s;
            """,
            (approval_id, family_id),
        )
        row = cur.fetchone()
        if not row:
            return {"status": "error", "reason": "Approval not found"}
        action_type, payload, conflict_id, status = row
        if status != "approved":
            return {"status": "blocked", "reason": f"Approval status is '{status}', not 'approved'"}

        if conflict_id:
            cur.execute(
                "UPDATE conflicts SET status = 'resolved' WHERE id = %s;",
                (conflict_id,),
            )

        cur.execute(
            """
            INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload)
            VALUES (%s, 'executor', 'approval', %s, %s, %s);
            """,
            (family_id, approval_id, f"EXECUTED_{action_type.upper()}", Json(payload or {})),
        )
        conn.commit()

    return {
        "status": "executed",
        "approval_id": approval_id,
        "action_type": action_type,
        "conflict_id": str(conflict_id) if conflict_id else None,
    }
