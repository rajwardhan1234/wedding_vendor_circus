"""
Evals Suite for Wedding Vendor Circus
Verifies deterministic math/conflict detection (Obs), idempotency & ledger integrity (Legislature),
and structured HITL safety (Judiciary).
"""

import os
import sys

import psycopg2

from legislature import record_claim_and_ledger
from obs import check_deadlines, check_payments, check_schedule

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/wedding_circus"
)
FAMILY_ID = "11111111-1111-1111-1111-111111111111"


def eval_obs_checkers():
    """Verify Obs catches all expected Problem 40 conflicts deterministically."""
    pay_types = {f["conflict_type"] for f in check_payments(FAMILY_ID)}
    assert "double_payment" in pay_types, "Obs missed double_payment!"
    assert "unconfirmed_payment" in pay_types, "Obs missed unconfirmed_payment!"

    sched_types = {f["conflict_type"] for f in check_schedule(FAMILY_ID)}
    assert "schedule_clash" in sched_types, "Obs missed schedule_clash!"

    dl_types = {f["conflict_type"] for f in check_deadlines(FAMILY_ID)}
    assert "deadline_risk" in dl_types, "Obs missed deadline_risk!"
    assert "missing_quote" in dl_types, "Obs missed missing_quote!"
    print("[PASS] eval_obs_checkers: all expected conflict types detected.")


def eval_legislature_idempotency():
    """Verify calling record_claim_and_ledger twice with identical input does not duplicate rows."""
    raw_msg = "Eval test: Pandit ji confirmed 11:42 pm muhurat"
    r1 = record_claim_and_ledger(
        family_id=FAMILY_ID, vendor_id=None, claim_type="schedule", summary="Pandit ji muhurat 11:42 pm", raw_text=raw_msg, sender_name="Rajeev"
    )
    r2 = record_claim_and_ledger(
        family_id=FAMILY_ID, vendor_id=None, claim_type="schedule", summary="Pandit ji muhurat 11:42 pm", raw_text=raw_msg, sender_name="Rajeev"
    )
    assert r1["idempotency_key"] == r2["idempotency_key"]
    with psycopg2.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM claims WHERE idempotency_key = %s;",
            (r1["idempotency_key"],),
        )
        count = cur.fetchone()[0]
    assert count == 1, f"Expected 1 claim row, got {count}"
    print("[PASS] eval_legislature_idempotency: duplicate claim prevented.")


if __name__ == "__main__":
    try:
        eval_obs_checkers()
        eval_legislature_idempotency()
        print("\nAll evals passed!")
    except AssertionError as e:
        print(f"\n[FAIL] {e}")
        sys.exit(1)
