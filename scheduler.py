"""
Scheduler Module
Triggers proactive checks (Obs -> Judiciary -> HITL -> The Speaker)
for morning digests and expiring hotel/vendor holds.
"""

from hitl import create_approval_requests
from judiciary import run_judiciary
from observability import trace_step
from obs import run_obs
from speaker import speak_status


@trace_step("Scheduler")
def run_daily_digest(family_id: str) -> dict:
    """Run Obs, evaluate with Judiciary, queue HITL approvals, and generate digest."""
    conflicts = run_obs(family_id, persist=True)
    verdicts = run_judiciary(family_id)
    approval_ids = create_approval_requests(family_id, verdicts)
    digest = speak_status(family_id, question="Give a crisp morning digest of urgent deadlines, clashes, and pending approvals.")
    return {
        "conflicts_found": len(conflicts),
        "approvals_created": len(approval_ids),
        "digest": digest,
    }
