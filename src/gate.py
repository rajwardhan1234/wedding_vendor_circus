"""Gate: deterministic code-only resolver for pending approvals and questions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

YES_WORDS = {
    "yes",
    "y",
    "yeah",
    "yep",
    "ok",
    "okay",
    "haan",
    "ha",
    "yes please",
    "sure",
    "go ahead",
    "kar do",
    "theek hai",
}
NO_WORDS = {"no", "n", "nope", "nahi", "cancel", "reject", "stop"}
QUESTION_STARTS = {
    "what", "when", "where", "who", "how", "why", "which",
    "is", "are", "do", "does", "show", "list", "tell",
}
UPDATE_STARTS = {
    "add", "create", "update", "change", "move", "merge",
    "confirm", "paid", "pay", "transferred", "booked", "record", "set",
}


def _looks_like_new_request(raw: str, norm: str) -> bool:
    words = norm.split()
    return (
        raw.strip().endswith("?")
        or (bool(words) and (words[0] in QUESTION_STARTS or words[0] in UPDATE_STARTS))
        or len(words) > 10
    )


def _normalize(text: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace."""
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    return " ".join(cleaned.split())


def format_pick_option_question(prompt: str, options: list[Any]) -> str:
    """Format a pick_option question with numbered options."""
    lines = [prompt]
    for idx, opt in enumerate(options, 1):
        lines.append(f"{idx}. {opt}")
    return "\n".join(lines)


@dataclass(frozen=True)
class GateResult:
    """Outcome of running the Gate on an incoming message."""

    resolved: bool
    decision: str | None = None  # "yes", "no", "answered", "reprompt", "nothing_pending", or None
    value: Any = None
    pending: dict[str, Any] | None = None


def evaluate_gate(message_text: str, pending: dict[str, Any] | None) -> GateResult:
    """Check if message_text resolves the pending item; otherwise pass through."""
    norm = _normalize(message_text)

    if not pending:
        if norm in YES_WORDS or norm in NO_WORDS:
            return GateResult(resolved=True, decision="nothing_pending")
        return GateResult(resolved=False)

    cleaned = message_text.strip()
    pending_type = pending.get("type")

    if pending_type == "approval":
        if norm in YES_WORDS:
            return GateResult(resolved=True, decision="yes", value=True, pending=pending)
        if norm in NO_WORDS:
            return GateResult(resolved=True, decision="no", value=False, pending=pending)
        return GateResult(resolved=False)

    if pending_type == "question":
        kind = pending.get("kind")
        if kind == "pick_option":
            options = pending.get("options") or []
            if norm in NO_WORDS:
                return GateResult(resolved=True, decision="no", value=False, pending=pending)

            # 1. Match by 1-based index
            if norm.isdigit():
                idx = int(norm) - 1
                if 0 <= idx < len(options):
                    return GateResult(
                        resolved=True, decision="answered", value=options[idx], pending=pending
                    )

            # 2. Match by exact normalized option text
            exact_matches = [opt for opt in options if _normalize(str(opt)) == norm]
            if len(exact_matches) == 1:
                return GateResult(
                    resolved=True, decision="answered", value=exact_matches[0], pending=pending
                )

            # 3. Match by comparing digits in reply with digits in each option (e.g. "14th is correct" -> "Feb 14")
            negation_words = {"wrong", "not", "neither", "incorrect"}
            reply_digits = set(re.findall(r"\d+", norm))
            if reply_digits and not (negation_words & set(norm.split())):
                digit_matches = [
                    opt for opt in options if reply_digits & set(re.findall(r"\d+", str(opt)))
                ]
                if len(digit_matches) == 1:
                    return GateResult(
                        resolved=True, decision="answered", value=digit_matches[0], pending=pending
                    )

            choices = " or ".join(str(i) for i in range(1, len(options) + 1))
            return GateResult(
                resolved=True,
                decision="reprompt",
                value=f"Please reply {choices}.",
                pending=pending,
            )

        if kind == "missing_field":
            if norm in NO_WORDS:
                return GateResult(resolved=True, decision="no", value=None, pending=pending)
            if norm in YES_WORDS:
                field_label = str(
                    (pending.get("context") or {}).get("field", "value")
                ).replace("_", " ")
                return GateResult(
                    resolved=True,
                    decision="reprompt",
                    value=f"Please reply with the {field_label} (or say 'cancel').",
                    pending=pending,
                )
            if _looks_like_new_request(message_text, norm):
                return GateResult(resolved=False)
            if cleaned:
                return GateResult(
                    resolved=True, decision="answered", value=cleaned, pending=pending
                )

    return GateResult(resolved=False)
