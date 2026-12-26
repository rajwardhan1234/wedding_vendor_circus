"""Hand: deterministic record maintainer (propose, ask family, commit + ledger)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

DATE_FIELDS = ("event_date", "wedding_date", "paid_on")
TIME_FIELDS = ("start_time", "end_time", "curfew_time")
REQUIRED = {
    "create_event": ["name"],
    "update_event": ["name"],
    "create_vendor": ["name"],
    "update_vendor": ["name"],
    "record_payment": ["vendor_name", "amount"],
    "link_event_vendor": ["event_name", "vendor_name"],
    "merge_events": ["keep_name", "remove_name"],
}
ENUMS = {
    "quote_type": {"per_plate", "total", "per_hour"},
    "booking_status": {"inquiry", "held", "booked", "cancelled"},
    "method": {"UPI", "cash", "bank"},
}


def parse_date_text(text: Any, default_year: int | None = None) -> str | None:
    """Parse common date strings into ISO YYYY-MM-DD, optionally using default_year."""
    t = str(text).strip().replace(",", "").title()
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    if default_year:
        for fmt in ("%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(f"{t} {default_year}", fmt).date().isoformat()
            except ValueError:
                pass
    return None


def clean_args(command: str, args: dict[str, Any], default_year: int | None = None) -> dict[str, Any]:
    """Validate and normalize command arguments, raising NeedsInput on bad/missing values."""
    out = dict(args)
    for f in REQUIRED.get(command, []):
        if out.get(f) in (None, ""):
            raise NeedsInput(f, f"What is the {f.replace('_', ' ')}?")
    for f in DATE_FIELDS:
        if out.get(f) is not None:
            iso = parse_date_text(out[f], default_year)
            if not iso:
                raise NeedsInput(f, f"I couldn't read '{out[f]}' as a date. Please reply like 13 Feb 2027.")
            out[f] = iso
    for f in TIME_FIELDS:
        if out.get(f) is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(out[f])):
            raise NeedsInput(f, f"I couldn't read '{out[f]}' as a time. Please reply like 18:30.")
    for f, allowed in ENUMS.items():
        if out.get(f) is not None and out[f] not in allowed:
            raise NeedsInput(f, f"'{out[f]}' isn't valid for {f}. Choose one of: {', '.join(sorted(allowed))}.")
    lo, hi = out.get("guests_min"), out.get("guests_max")
    if lo is not None and hi is not None and lo > hi:
        raise NeedsInput("guests_max", "The maximum is lower than the minimum. What is the maximum guest count?")
    if command == "record_payment" and float(out["amount"]) <= 0:
        raise NeedsInput("amount", "The amount must be more than 0. What was paid?")
    return out


EVENT_FIELDS = ("event_date", "start_time", "end_time", "venue", "guests_min", "guests_max", "status")
VENDOR_FIELDS = ("category", "quote_amount", "quote_type", "is_written", "guest_cap", "budget", "booking_status", "hold_expires_at", "curfew_time", "notes")
WEDDING_FIELDS = ("name", "wedding_date", "venue", "city")


def _json_val(v: Any) -> Any:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    return str(v)


def _norm_val(v: Any) -> str:
    if v is None:
        return ""
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


class NeedsInput(Exception):
    """Raised when Hand needs clarification from the family before building a proposal."""

    def __init__(self, field: str, prompt: str):
        super().__init__(prompt)
        self.field = field
        self.prompt = prompt


class Hand:
    """Validates UPDATE commands, builds proposals, and commits approved changes atomically."""

    def __init__(self, conn):
        self.conn = conn

    def _wedding_year(self, wedding_id: str) -> int | None:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT EXTRACT(YEAR FROM wedding_date) AS yr FROM wedding WHERE id = %s",
                (wedding_id,),
            )
            row = cur.fetchone()
        if row and row.get("yr") is not None:
            return int(row["yr"])
        return None

    def _vendor_not_found(self, wedding_id: str, vendor_name: str) -> NeedsInput:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT name FROM vendors WHERE wedding_id = %s ORDER BY name",
                (wedding_id,),
            )
            existing = [r["name"] for r in cur.fetchall()]
        existing_str = ", ".join(existing) if existing else "none"
        return NeedsInput(
            "vendor_name",
            f"I don't have a vendor called {vendor_name}. Existing: {existing_str}. Which did you mean?",
        )

    def build_proposal(
        self,
        wedding_id: str,
        command: str,
        args: dict[str, Any],
        sender_member_id: str | None = None,
        pending_events: set[str] | None = None,
        pending_vendors: set[str] | None = None,
    ) -> dict[str, Any]:
        """Resolve entity IDs, validate inputs, and return a proposal dict."""
        resolved_args = clean_args(command, args, default_year=self._wedding_year(wedding_id))
        changes: list[dict[str, Any]] = []

        if command in ("create_event", "update_event"):
            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, event_date, start_time, end_time, venue, guests_min, guests_max, status
                    FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)
                    """,
                    (wedding_id, args.get("name", "")),
                )
                existing = cur.fetchone()
            if existing:
                changes = [
                    {"field": f, "old": _json_val(existing[f]), "new": _json_val(args[f])}
                    for f in EVENT_FIELDS
                    if args.get(f) is not None and _norm_val(existing[f]) != _norm_val(args[f])
                ]

        elif command in ("create_vendor", "update_vendor"):
            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, category, quote_amount, quote_type, is_written, guest_cap, budget, booking_status, hold_expires_at, curfew_time, notes
                    FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)
                    """,
                    (wedding_id, args.get("name", "")),
                )
                existing = cur.fetchone()
            if existing:
                changes = [
                    {"field": f, "old": _json_val(existing[f]), "new": _json_val(args[f])}
                    for f in VENDOR_FIELDS
                    if args.get(f) is not None and _norm_val(existing[f]) != _norm_val(args[f])
                ]

        elif command == "update_wedding":
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name, wedding_date, venue, city FROM wedding WHERE id = %s",
                    (wedding_id,),
                )
                existing = cur.fetchone()
            if existing:
                changes = [
                    {"field": f, "old": _json_val(existing[f]), "new": _json_val(args[f])}
                    for f in WEDDING_FIELDS
                    if args.get(f) is not None and _norm_val(existing[f]) != _norm_val(args[f])
                ]

        elif command == "merge_events":
            keep_name = args.get("keep_name", "")
            remove_name = args.get("remove_name", "")
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, keep_name),
                )
                keep_row = cur.fetchone()
                cur.execute(
                    "SELECT id, name FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, remove_name),
                )
                remove_row = cur.fetchone()
            if not keep_row or not remove_row:
                raise ValueError("Both keep_name and remove_name events must exist to merge")
            if keep_row["id"] == remove_row["id"]:
                raise ValueError("Cannot merge an event with itself")
            resolved_args["keep_id"] = str(keep_row["id"])
            resolved_args["keep_name"] = keep_row["name"]
            resolved_args["remove_id"] = str(remove_row["id"])
            resolved_args["remove_name"] = remove_row["name"]
            changes = [{"field": "merge", "old": remove_row["name"], "new": keep_row["name"]}]

        elif command in ("record_payment", "confirm_payment"):
            vendor_name = args.get("vendor_name")
            if not vendor_name and not args.get("payment_id"):
                raise ValueError(f"vendor_name is required for {command}")
            if command == "record_payment":
                amount = args.get("amount")
                if amount is None or float(amount) <= 0:
                    raise ValueError("amount must be > 0 for record_payment")

            if vendor_name:
                with self.conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, name FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, vendor_name),
                    )
                    vendor = cur.fetchone()
                if not vendor:
                    if pending_vendors and vendor_name.strip().lower() in pending_vendors:
                        resolved_args["vendor_id"] = None
                        resolved_args["vendor_name"] = vendor_name
                    else:
                        raise self._vendor_not_found(wedding_id, vendor_name)
                else:
                    resolved_args["vendor_id"] = str(vendor["id"])
                    resolved_args["vendor_name"] = vendor["name"]

            if command == "record_payment":
                payer = args.get("paid_by_name")
                if payer:
                    with self.conn.cursor() as cur:
                        cur.execute(
                            "SELECT id FROM members WHERE wedding_id = %s AND lower(name) = lower(%s)",
                            (wedding_id, payer),
                        )
                        row = cur.fetchone()
                    if not row:
                        raise NeedsInput(
                            "paid_by_name",
                            f"I don't know a member called {payer}. Who paid?",
                        )
                    resolved_args["paid_by"] = str(row["id"])
                else:
                    resolved_args["paid_by"] = sender_member_id

        elif command == "link_event_vendor":
            ev_name = args.get("event_name", "")
            vn_name = args.get("vendor_name", "")
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, ev_name),
                )
                ev = cur.fetchone()
                if not ev:
                    if pending_events and ev_name.strip().lower() in pending_events:
                        resolved_args["event_id"] = None
                    else:
                        raise ValueError(f"Event '{ev_name}' not found")
                else:
                    resolved_args["event_id"] = str(ev["id"])

                cur.execute(
                    "SELECT id, name FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, vn_name),
                )
                vn = cur.fetchone()
            if not vn:
                if pending_vendors and vn_name.strip().lower() in pending_vendors:
                    resolved_args["vendor_id"] = None
                else:
                    raise self._vendor_not_found(wedding_id, vn_name)
            else:
                resolved_args["vendor_id"] = str(vn["id"])

        proposal: dict[str, Any] = {"command": command, "args": resolved_args}
        if changes:
            proposal["changes"] = changes
        return proposal

    def commit_proposal(
        self,
        wedding_id: str,
        proposal: dict[str, Any],
        approved_by: str,
        source_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Commit an approved proposal in one transaction and write a ledger row."""
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT can_approve FROM members WHERE id = %s AND wedding_id = %s",
                (approved_by, wedding_id),
            )
            member = cur.fetchone()
            if not member or not member["can_approve"]:
                raise PermissionError("Member does not have approval permission")

            command = proposal["command"]
            args = proposal["args"]

            if command == "update_wedding":
                cur.execute(
                    """
                    UPDATE wedding
                    SET name = COALESCE(%s, name),
                        wedding_date = COALESCE(%s, wedding_date),
                        venue = COALESCE(%s, venue),
                        city = COALESCE(%s, city)
                    WHERE id = %s
                    RETURNING id
                    """,
                    (
                        args.get("name"),
                        args.get("wedding_date"),
                        args.get("venue"),
                        args.get("city"),
                        wedding_id,
                    ),
                )
                entity_id = str(cur.fetchone()["id"])
                entity_type, action = "wedding", "update"

            elif command in ("create_event", "update_event"):
                cur.execute(
                    "SELECT id FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, args["name"]),
                )
                existing = cur.fetchone()
                if existing:
                    cur.execute(
                        """
                        UPDATE events
                        SET event_date = COALESCE(%s, event_date),
                            start_time = COALESCE(%s, start_time),
                            end_time = COALESCE(%s, end_time),
                            venue = COALESCE(%s, venue),
                            guests_min = COALESCE(%s, guests_min),
                            guests_max = COALESCE(%s, guests_max),
                            status = COALESCE(%s, status),
                            updated_at = now()
                        WHERE id = %s
                        RETURNING id
                        """,
                        (
                            args.get("event_date"),
                            args.get("start_time"),
                            args.get("end_time"),
                            args.get("venue"),
                            args.get("guests_min"),
                            args.get("guests_max"),
                            args.get("status"),
                            existing["id"],
                        ),
                    )
                    entity_id = str(cur.fetchone()["id"])
                    entity_type, action = "event", "update"
                else:
                    cur.execute(
                        """
                        INSERT INTO events (wedding_id, name, event_date, start_time, end_time, venue, guests_min, guests_max, status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, 'planned'))
                        RETURNING id
                        """,
                        (
                            wedding_id,
                            args["name"],
                            args.get("event_date"),
                            args.get("start_time"),
                            args.get("end_time"),
                            args.get("venue"),
                            args.get("guests_min"),
                            args.get("guests_max"),
                            args.get("status"),
                        ),
                    )
                    entity_id = str(cur.fetchone()["id"])
                    entity_type, action = "event", "create"

            elif command in ("create_vendor", "update_vendor"):
                cur.execute(
                    "SELECT id FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, args["name"]),
                )
                existing = cur.fetchone()
                if existing:
                    cur.execute(
                        """
                        UPDATE vendors
                        SET category = COALESCE(%s, category),
                            quote_amount = COALESCE(%s, quote_amount),
                            quote_type = COALESCE(%s, quote_type),
                            is_written = COALESCE(%s, is_written),
                            guest_cap = COALESCE(%s, guest_cap),
                            budget = COALESCE(%s, budget),
                            booking_status = COALESCE(%s, booking_status),
                            hold_expires_at = COALESCE(%s, hold_expires_at),
                            curfew_time = COALESCE(%s, curfew_time),
                            notes = COALESCE(%s, notes),
                            updated_at = now()
                        WHERE id = %s
                        RETURNING id
                        """,
                        (
                            args.get("category"),
                            args.get("quote_amount"),
                            args.get("quote_type"),
                            args.get("is_written"),
                            args.get("guest_cap"),
                            args.get("budget"),
                            args.get("booking_status"),
                            args.get("hold_expires_at"),
                            args.get("curfew_time"),
                            args.get("notes"),
                            existing["id"],
                        ),
                    )
                    entity_id = str(cur.fetchone()["id"])
                    entity_type, action = "vendor", "update"
                else:
                    cur.execute(
                        """
                        INSERT INTO vendors (wedding_id, name, category, quote_amount, quote_type, is_written, guest_cap, budget, booking_status, hold_expires_at, curfew_time, notes)
                        VALUES (%s, %s, %s, %s, %s, COALESCE(%s, false), %s, %s, COALESCE(%s, 'inquiry'), %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            wedding_id,
                            args["name"],
                            args.get("category"),
                            args.get("quote_amount"),
                            args.get("quote_type"),
                            args.get("is_written"),
                            args.get("guest_cap"),
                            args.get("budget"),
                            args.get("booking_status"),
                            args.get("hold_expires_at"),
                            args.get("curfew_time"),
                            args.get("notes"),
                        ),
                    )
                    entity_id = str(cur.fetchone()["id"])
                    entity_type, action = "vendor", "create"

                for ev_name in args.get("events") or []:
                    cur.execute(
                        "SELECT id FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, ev_name),
                    )
                    ev_row = cur.fetchone()
                    if ev_row:
                        cur.execute(
                            "INSERT INTO event_vendors (event_id, vendor_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            (ev_row["id"], entity_id),
                        )

            elif command == "merge_events":
                keep_id = args["keep_id"]
                remove_id = args["remove_id"]
                cur.execute(
                    """
                    UPDATE events AS keep_ev
                    SET event_date = COALESCE(keep_ev.event_date, rem_ev.event_date),
                        start_time = COALESCE(keep_ev.start_time, rem_ev.start_time),
                        end_time = COALESCE(keep_ev.end_time, rem_ev.end_time),
                        venue = COALESCE(keep_ev.venue, rem_ev.venue),
                        guests_min = COALESCE(keep_ev.guests_min, rem_ev.guests_min),
                        guests_max = COALESCE(keep_ev.guests_max, rem_ev.guests_max),
                        updated_at = now()
                    FROM events AS rem_ev
                    WHERE keep_ev.id = %s AND rem_ev.id = %s
                    """,
                    (keep_id, remove_id),
                )
                cur.execute(
                    """
                    INSERT INTO event_vendors (event_id, vendor_id)
                    SELECT %s, vendor_id FROM event_vendors WHERE event_id = %s
                    ON CONFLICT DO NOTHING
                    """,
                    (keep_id, remove_id),
                )
                cur.execute("DELETE FROM event_vendors WHERE event_id = %s", (remove_id,))
                cur.execute("DELETE FROM events WHERE id = %s", (remove_id,))
                entity_id = keep_id
                entity_type, action = "event", "merge"

            elif command == "record_payment":
                vendor_id = args.get("vendor_id")
                if not vendor_id and args.get("vendor_name"):
                    cur.execute(
                        "SELECT id FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, args["vendor_name"]),
                    )
                    v_row = cur.fetchone()
                    if not v_row:
                        raise ValueError(f"Vendor '{args['vendor_name']}' not found")
                    vendor_id = str(v_row["id"])
                # Ignore any status from Brain: only confirmed if a UPI/txn reference is present and approver approves.
                pay_status = "confirmed" if args.get("reference") else "unverified"
                cur.execute(
                    """
                    INSERT INTO payments (wedding_id, vendor_id, paid_by, amount, status, reference, method, paid_on, source_message_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        wedding_id,
                        vendor_id,
                        args.get("paid_by") or approved_by,
                        args["amount"],
                        pay_status,
                        args.get("reference"),
                        args.get("method"),
                        args.get("paid_on"),
                        source_message_id,
                    ),
                )
                entity_id = str(cur.fetchone()["id"])
                entity_type, action = "payment", "create"

            elif command == "confirm_payment":
                payment_id = args.get("payment_id")
                if payment_id:
                    cur.execute(
                        """
                        UPDATE payments
                        SET status = 'confirmed'
                        WHERE id = %s AND wedding_id = %s AND status = 'unverified'
                        RETURNING id
                        """,
                        (payment_id, wedding_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE payments
                        SET status = 'confirmed'
                        WHERE id = (
                            SELECT id FROM payments
                            WHERE wedding_id = %s
                              AND vendor_id = %s
                              AND status = 'unverified'
                              AND (%s::numeric IS NULL OR amount = %s::numeric)
                              AND (%s::text IS NULL OR reference = %s::text)
                            ORDER BY created_at DESC
                            LIMIT 1
                        )
                        RETURNING id
                        """,
                        (
                            wedding_id,
                            args["vendor_id"],
                            args.get("amount"),
                            args.get("amount"),
                            args.get("reference"),
                            args.get("reference"),
                        ),
                    )
                updated = cur.fetchone()
                if not updated:
                    raise ValueError("No matching unverified payment found to confirm")
                entity_id = str(updated["id"])
                entity_type, action = "payment", "approve"

            elif command == "link_event_vendor":
                event_id = args.get("event_id")
                vendor_id = args.get("vendor_id")
                if not event_id and args.get("event_name"):
                    cur.execute(
                        "SELECT id FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, args["event_name"]),
                    )
                    e_row = cur.fetchone()
                    if not e_row:
                        raise ValueError(f"Event '{args['event_name']}' not found")
                    event_id = str(e_row["id"])
                if not vendor_id and args.get("vendor_name"):
                    cur.execute(
                        "SELECT id FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, args["vendor_name"]),
                    )
                    v_row = cur.fetchone()
                    if not v_row:
                        raise ValueError(f"Vendor '{args['vendor_name']}' not found")
                    vendor_id = str(v_row["id"])
                cur.execute(
                    """
                    INSERT INTO event_vendors (event_id, vendor_id)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (event_id, vendor_id),
                )
                entity_id = vendor_id
                entity_type, action = "vendor", "update"

            elif command == "resolve_duplicate_payment":
                payment_id = args["payment_id"]
                resolution = args["resolution"]  # "same" or "separate"
                new_status = "reversed" if resolution == "same" else "confirmed"
                ledger_action = "reject" if resolution == "same" else "approve"
                cur.execute(
                    """
                    UPDATE payments
                    SET status = %s
                    WHERE id = %s AND wedding_id = %s AND status = 'unverified'
                    RETURNING id
                    """,
                    (new_status, payment_id, wedding_id),
                )
                updated = cur.fetchone()
                if not updated:
                    raise ValueError(f"Unverified payment '{payment_id}' not found")
                entity_id = str(updated["id"])
                entity_type, action = "payment", ledger_action

            else:
                raise ValueError(f"Unsupported commit command: {command}")

            ledger_changes = proposal.get("changes") or [{"command": command, "args": args}]
            cur.execute(
                """
                INSERT INTO ledger (wedding_id, entity_type, entity_id, action, changes, approved_by, source_message_id)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s)
                RETURNING id
                """,
                (
                    wedding_id,
                    entity_type,
                    entity_id,
                    action,
                    json.dumps(ledger_changes),
                    approved_by,
                    source_message_id,
                ),
            )
            ledger_id = str(cur.fetchone()["id"])

        return {"entity_type": entity_type, "entity_id": entity_id, "ledger_id": ledger_id}
