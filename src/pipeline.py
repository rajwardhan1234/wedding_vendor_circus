"""End-to-end message pipeline connecting Memory, Gate, Brain, Hand, FL, Eye, and Mouth."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from src.brain import Brain
from src.eye import Eye
from src.fl import FL
from src.gate import evaluate_gate
from src.hand import Hand, NeedsInput
from src.memory import Memory
from src.mouth import Mouth

logger = logging.getLogger(__name__)

ERROR_REPLY = "I couldn't process that, nothing was saved"
PENDING_TTL = timedelta(hours=24)


def _expiry() -> datetime:
    return datetime.now(timezone.utc) + PENDING_TTL


def format_approval_question(
    proposals: list[dict[str, Any]], findings: list[dict[str, str]]
) -> str:
    """Build the family approval prompt purely in code using a deterministic template."""
    lines: list[str] = ["Please review the proposed update(s):"]
    for idx, prop in enumerate(proposals, 1):
        cmd = prop.get("command", "update")
        args = prop.get("args", {})
        changes = prop.get("changes")
        if changes:
            target = args.get("name") or args.get("keep_name") or cmd
            diff_parts = [
                f"{c['field']} {c['old']} → {c['new']}" if c.get("old") is not None else f"{c['field']}={c['new']}"
                for c in changes
            ]
            lines.append(f"{idx}. {target}: {', '.join(diff_parts)}")
        else:
            summary_parts = [f"{k}={v}" for k, v in args.items() if v is not None]
            lines.append(f"{idx}. {cmd}: {', '.join(summary_parts) or 'no details'}")

    if findings:
        lines.append("")
        lines.append("Checks / Warnings:")
        for f in findings:
            lines.append(f"- [{f.get('kind', 'info')}] {f.get('message', '')}")

    lines.append("")
    lines.append("Reply yes or no.")
    return "\n".join(lines)


def _known_names(conn, wedding_id: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    with conn.cursor() as cur:
        for key, table in (("events", "events"), ("vendors", "vendors"), ("members", "members")):
            cur.execute(
                f"SELECT name FROM {table} WHERE wedding_id = %s ORDER BY name",
                (wedding_id,),
            )
            out[key] = [r["name"] for r in cur.fetchall()]
    return out


def _load_member(conn, member_id: str) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id::text, wedding_id::text, name, role, can_approve FROM members WHERE id = %s",
            (member_id,),
        )
        row = cur.fetchone()
    if not row:
        raise ValueError(f"Session member '{member_id}' not found")
    return dict(row)


def handle_message(
    conn,
    chat_id: str,
    member_id: str,
    text: str,
    brain: Brain | None = None,
    mouth: Mouth | None = None,
) -> str:
    """Process one incoming chat message in spec order and return the bot reply."""
    mem = Memory(conn)
    member = _load_member(conn, member_id)
    wedding_id = member["wedding_id"]

    user_msg = mem.log_message(wedding_id, chat_id, "user", text, member_id=member_id)
    source_message_id = str(user_msg["id"])

    # Savepoint so any downstream failure rolls back cleanly without losing the user message log
    with conn.cursor() as cur:
        cur.execute("SAVEPOINT pipeline_turn")

    gate_res = None
    try:
        hand = Hand(conn)
        fl = FL(conn)
        eye = Eye(conn)
        brain_client = brain or Brain()
        mouth_client = mouth or Mouth()

        pending = mem.get_active_pending(chat_id)
        gate_res = evaluate_gate(text, pending)

        if gate_res.resolved:
            if gate_res.decision == "yes" and not member["can_approve"]:
                reply = "Only an approver can say yes to this. The change is still waiting."
            else:
                reply = _handle_gate_resolved(
                    mem=mem,
                    hand=hand,
                    fl=fl,
                    chat_id=chat_id,
                    wedding_id=wedding_id,
                    member_id=member_id,
                    source_message_id=source_message_id,
                    gate_res=gate_res,
                )
        else:
            dropped_question = bool(pending and pending.get("type") == "question")
            if dropped_question:
                mem.clear_pending(chat_id)

            recent_turns = mem.get_recent_turns(chat_id, limit=10)
            brain_context = {"sender_name": member["name"], **_known_names(conn, wedding_id)}
            commands = brain_client.classify_and_extract_many(
                text, recent_turns, context=brain_context
            )

            update_cmds = [c for c in commands if c.route == "UPDATE"]
            query_cmds = [c for c in commands if c.route == "QUERY"]
            chat_cmds = [c for c in commands if c.route == "CHAT"]

            reply_parts: list[str] = []

            if update_cmds and pending and pending.get("type") == "approval":
                waiting = pending.get("proposals") or [pending["proposal"]]
                reply_parts.append(
                    "A change is still waiting for approval. Reply yes or no first, "
                    "then send the new update.\n\n"
                    + format_approval_question(waiting, pending.get("findings", []))
                )
                update_cmds = []

            if update_cmds:
                proposals: list[dict[str, Any]] = []
                all_findings: list[dict[str, str]] = []
                needs_input_reply: str | None = None
                batch_events: set[str] = set()
                batch_vendors: set[str] = set()
                for c in update_cmds:
                    try:
                        prop = hand.build_proposal(
                            wedding_id,
                            c.command,
                            c.args,
                            sender_member_id=member_id,
                            pending_events=batch_events,
                            pending_vendors=batch_vendors,
                        )
                    except NeedsInput as ni:
                        mem.set_pending(
                            chat_id=chat_id,
                            wedding_id=wedding_id,
                            pending={
                                "type": "question",
                                "kind": "missing_field",
                                "options": [],
                                "context": {
                                    "command": c.command,
                                    "args": c.args,
                                    "field": ni.field,
                                },
                            },
                            member_id=member_id,
                            expires_at=_expiry(),
                        )
                        needs_input_reply = ni.prompt
                        break
                    proposals.append(prop)
                    all_findings.extend(fl.check_proposal(wedding_id, prop))
                    if c.command in ("create_event", "update_event") and c.args.get("name"):
                        batch_events.add(str(c.args["name"]).strip().lower())
                    elif c.command in ("create_vendor", "update_vendor") and c.args.get("name"):
                        batch_vendors.add(str(c.args["name"]).strip().lower())

                if needs_input_reply is not None:
                    reply_parts.append(needs_input_reply)
                else:
                    mem.set_pending(
                        chat_id=chat_id,
                        wedding_id=wedding_id,
                        pending={
                            "type": "approval",
                            "proposal": proposals[0],
                            "proposals": proposals,
                            "findings": all_findings,
                        },
                        member_id=member_id,
                        expires_at=_expiry(),
                    )
                    reply_parts.append(format_approval_question(proposals, all_findings))

            for c in query_cmds:
                q_res = eye.run_query(wedding_id, c.command, c.args)
                q_conflicts = fl.check_query_conflicts(wedding_id, q_res)
                reply_parts.append(mouth_client.phrase_query_result(text, q_res, q_conflicts))

            if not update_cmds and not query_cmds and chat_cmds and not reply_parts:
                intent = chat_cmds[0].args.get("intent", "greeting")
                reply_parts.append(mouth_client.phrase_small_talk(intent))

            if dropped_question:
                reply_parts.insert(0, "(I've dropped my earlier question.)")

            reply = "\n\n".join(reply_parts) if reply_parts else ERROR_REPLY

        with conn.cursor() as cur:
            cur.execute("RELEASE SAVEPOINT pipeline_turn")

    except PermissionError:
        with conn.cursor() as cur:
            cur.execute("ROLLBACK TO SAVEPOINT pipeline_turn")
            cur.execute("RELEASE SAVEPOINT pipeline_turn")
        reply = "Only an approver can approve this. The change is still waiting."
    except Exception as exc:
        logger.exception("Pipeline error for chat_id=%s: %s", chat_id, exc)
        with conn.cursor() as cur:
            cur.execute("ROLLBACK TO SAVEPOINT pipeline_turn")
            cur.execute("RELEASE SAVEPOINT pipeline_turn")
        if gate_res is not None and gate_res.decision == "yes":
            mem.clear_pending(chat_id)
            reply = ERROR_REPLY + ". The pending change was cancelled, please send it again."
        else:
            reply = ERROR_REPLY

    mem.log_message(wedding_id, chat_id, "bot", reply, member_id=None)
    return reply


def _handle_gate_resolved(
    mem: Memory,
    hand: Hand,
    fl: FL,
    chat_id: str,
    wedding_id: str,
    member_id: str,
    source_message_id: str,
    gate_res,
) -> str:
    pending = gate_res.pending or {}

    if gate_res.decision == "nothing_pending":
        return "There's nothing waiting for approval."

    if gate_res.decision == "reprompt":
        return str(gate_res.value)

    if gate_res.decision == "no":
        mem.clear_pending(chat_id)
        return "Okay, cancelled. Nothing was saved."

    if gate_res.decision == "yes":
        proposals = pending.get("proposals") or (
            [pending["proposal"]] if pending.get("proposal") else []
        )
        for prop in proposals:
            if prop.get("command") == "flag_for_fl":
                continue
            hand.commit_proposal(
                wedding_id=wedding_id,
                proposal=prop,
                approved_by=member_id,
                source_message_id=source_message_id,
            )
        mem.clear_pending(chat_id)
        return f"Done — saved {len(proposals)} update(s) and recorded in the ledger."

    if gate_res.decision == "answered":
        context = dict(pending.get("context") or {})
        cmd = context.get("command")
        args = dict(context.get("args") or {})
        field = context.get("field")
        if field:
            args[field] = gate_res.value
        try:
            prop = hand.build_proposal(
                wedding_id, cmd, args, sender_member_id=member_id
            )
        except NeedsInput as ni:
            context["args"], context["field"] = args, ni.field
            mem.set_pending(
                chat_id=chat_id,
                wedding_id=wedding_id,
                pending={
                    "type": "question",
                    "kind": "missing_field",
                    "options": [],
                    "context": context,
                },
                member_id=member_id,
                expires_at=_expiry(),
            )
            return ni.prompt
        findings = fl.check_proposal(wedding_id, prop)
        mem.set_pending(
            chat_id=chat_id,
            wedding_id=wedding_id,
            pending={
                "type": "approval",
                "proposal": prop,
                "proposals": [prop],
                "findings": findings,
            },
            member_id=member_id,
            expires_at=_expiry(),
        )
        return format_approval_question([prop], findings)

    return ERROR_REPLY
