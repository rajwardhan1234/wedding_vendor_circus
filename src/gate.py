"""Gate: deterministic code-only resolver for pending approvals and questions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

YES_WORDS = {"yes", "y", "yeah", "yep", "ok", "okay", "approve", "approved", "confirm", "confirmed"}
NO_WORDS = {"no", "n", "nope", "nah", "cancel", "reject", "rejected", "decline", "stop"}


@dataclass(frozen=True)
class GateResult:
    """Outcome of running the Gate on an incoming message."""

    resolved: bool
    decision: str | None = None  # "yes", "no", "answered", or None (pass-through)
    value: Any = None
    pending: dict[str, Any] | None = None


def evaluate_gate(message_text: str, pending: dict[str, Any] | None) -> GateResult:
    """Check if message_text resolves the pending item; otherwise pass through."""
    if not pending:
        return GateResult(resolved=False)

    cleaned = message_text.strip()
    lowered = cleaned.lower()
    pending_type = pending.get("type")

    if pending_type == "approval":
        if lowered in YES_WORDS:
            return GateResult(resolved=True, decision="yes", value=True, pending=pending)
        if lowered in NO_WORDS:
            return GateResult(resolved=True, decision="no", value=False, pending=pending)
        return GateResult(resolved=False)

    if pending_type == "question":
        kind = pending.get("kind")
        if kind == "pick_option":
            options = pending.get("options") or []
            # Match by 1-based index ("1", "2", ...) or case-insensitive option text
            if cleaned.isdigit():
                idx = int(cleaned) - 1
                if 0 <= idx < len(options):
                    return GateResult(
                        resolved=True, decision="answered", value=options[idx], pending=pending
                    )
            for opt in options:
                if str(opt).strip().lower() == lowered:
                    return GateResult(
                        resolved=True, decision="answered", value=opt, pending=pending
                    )
            return GateResult(resolved=False)

        if kind == "missing_field":
            if lowered in NO_WORDS:
                return GateResult(resolved=True, decision="no", value=None, pending=pending)
            if cleaned:
                return GateResult(
                    resolved=True, decision="answered", value=cleaned, pending=pending
                )

    return GateResult(resolved=False)
