"""Hand: deterministic record maintainer (propose, ask family, commit + ledger)."""

from __future__ import annotations

import json
from typing import Any


class Hand:
    """Validates UPDATE commands, builds proposals, and commits approved changes atomically."""

    def __init__(self, conn):
        self.conn = conn

    def build_proposal(self, wedding_id: str, command: str, args: dict[str, Any]) -> dict[str, Any]:
        """Resolve entity IDs, validate inputs, and return a proposal dict."""
        resolved_args = dict(args)

        if command == "record_payment":
            vendor_name = args.get("vendor_name")
            if not vendor_name:
                raise ValueError("vendor_name is required for record_payment")
            amount = args.get("amount")
            if amount is None or float(amount) <= 0:
                raise ValueError("amount must be > 0 for record_payment")

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, vendor_name),
                )
                vendor = cur.fetchone()
                if not vendor:
                    raise ValueError(f"Vendor '{vendor_name}' not found")
                resolved_args["vendor_id"] = str(vendor["id"])
                resolved_args["vendor_name"] = vendor["name"]

        elif command == "link_event_vendor":
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, args.get("event_name", "")),
                )
                ev = cur.fetchone()
                if not ev:
                    raise ValueError(f"Event '{args.get('event_name')}' not found")

                cur.execute(
                    "SELECT id, name FROM vendors WHERE wedding_id = %s AND lower(name) = lower(%s)",
                    (wedding_id, args.get("vendor_name", "")),
                )
                vn = cur.fetchone()
                if not vn:
                    raise ValueError(f"Vendor '{args.get('vendor_name')}' not found")

                resolved_args["event_id"] = str(ev["id"])
                resolved_args["vendor_id"] = str(vn["id"])

        return {"command": command, "args": resolved_args}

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
                            args.get("notes"),
                            existing["id"],
                        ),
                    )
                    entity_id = str(cur.fetchone()["id"])
                    entity_type, action = "vendor", "update"
                else:
                    cur.execute(
                        """
                        INSERT INTO vendors (wedding_id, name, category, quote_amount, quote_type, is_written, guest_cap, budget, booking_status, hold_expires_at, notes)
                        VALUES (%s, %s, %s, %s, %s, COALESCE(%s, false), %s, %s, COALESCE(%s, 'inquiry'), %s, %s)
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

            elif command == "record_payment":
                pay_status = args.get("status") or "confirmed"
                cur.execute(
                    """
                    INSERT INTO payments (wedding_id, vendor_id, paid_by, amount, status, reference, method, paid_on, source_message_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        wedding_id,
                        args["vendor_id"],
                        approved_by,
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

            elif command == "link_event_vendor":
                cur.execute(
                    """
                    INSERT INTO event_vendors (event_id, vendor_id)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (args["event_id"], args["vendor_id"]),
                )
                entity_id = args["vendor_id"]
                entity_type, action = "vendor", "update"

            else:
                raise ValueError(f"Unsupported commit command: {command}")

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
                    json.dumps([{"command": command, "args": args}]),
                    approved_by,
                    source_message_id,
                ),
            )
            ledger_id = str(cur.fetchone()["id"])

        return {"entity_type": entity_type, "entity_id": entity_id, "ledger_id": ledger_id}
