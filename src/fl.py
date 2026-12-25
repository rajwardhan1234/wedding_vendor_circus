"""FL (Frontal Lobe): deterministic duplicate, clash, capacity, and budget checks."""

from __future__ import annotations

from typing import Any


class FL:
    """Runs deterministic checks on a proposed UPDATE before asking the family."""

    def __init__(self, conn):
        self.conn = conn

    def check_proposal(self, wedding_id: str, proposal: dict[str, Any]) -> list[dict[str, str]]:
        """Return a list of findings (warnings/conflicts) for the given proposal."""
        command = proposal.get("command")
        args = proposal.get("args", {})
        findings: list[dict[str, str]] = []

        if command == "flag_for_fl":
            findings.append(
                {
                    "kind": "needs_review",
                    "message": f"{args.get('reason', 'Unclear details')}: {args.get('raw_content', '')}",
                }
            )
            return findings

        if command == "record_payment":
            findings.extend(self._check_payment(wedding_id, args))
        elif command in ("create_event", "update_event"):
            findings.extend(self._check_event_clash(wedding_id, args))
        elif command in ("create_vendor", "update_vendor"):
            findings.extend(self._check_vendor_constraints(wedding_id, args))
        elif command == "link_event_vendor":
            findings.extend(self._check_guest_cap(wedding_id, args))

        return findings

    def _check_vendor_constraints(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        curfew = args.get("curfew_time")
        if curfew:
            for ev_name in args.get("events") or []:
                with self.conn.cursor() as cur:
                    cur.execute(
                        "SELECT name, end_time FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, ev_name),
                    )
                    ev = cur.fetchone()
                if ev and ev["end_time"] is not None:
                    end_str = str(ev["end_time"])[:5]
                    if end_str == "00:00" or end_str > curfew:
                        findings.append(
                            {
                                "kind": "curfew_conflict",
                                "message": f"'{args.get('name', 'Vendor')}' has a curfew at {curfew}, but '{ev['name']}' ends at {end_str}.",
                            }
                        )
        return findings

    def _check_payment(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        vendor_id = args.get("vendor_id")
        amount = args.get("amount")
        reference = args.get("reference")
        paid_on = args.get("paid_on")

        if not vendor_id:
            return findings

        with self.conn.cursor() as cur:
            if reference:
                cur.execute(
                    "SELECT id FROM payments WHERE vendor_id = %s AND reference = %s",
                    (vendor_id, reference),
                )
                if cur.fetchone():
                    findings.append(
                        {
                            "kind": "duplicate_reference",
                            "message": f"Payment with reference '{reference}' already exists for this vendor.",
                        }
                    )

            if amount is not None:
                cur.execute(
                    """
                    SELECT id FROM payments
                    WHERE vendor_id = %s AND amount = %s
                      AND (paid_on IS NOT DISTINCT FROM %s)
                    """,
                    (vendor_id, amount, paid_on),
                )
                if cur.fetchone():
                    findings.append(
                        {
                            "kind": "duplicate_payment",
                            "message": f"A payment of {amount} INR on {paid_on or 'unknown date'} already exists for this vendor.",
                        }
                    )

            cur.execute(
                """
                SELECT v.budget, vb.confirmed_paid
                FROM vendors v
                JOIN vendor_balances vb ON vb.vendor_id = v.id
                WHERE v.id = %s AND v.wedding_id = %s
                """,
                (vendor_id, wedding_id),
            )
            row = cur.fetchone()
            if row and row["budget"] is not None and amount is not None:
                new_total = float(row["confirmed_paid"]) + float(amount)
                if new_total > float(row["budget"]):
                    findings.append(
                        {
                            "kind": "budget_overrun",
                            "message": f"Total paid ({new_total:.2f}) would exceed budget ({float(row['budget']):.2f}).",
                        }
                    )

        return findings

    def _check_event_clash(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        event_date = args.get("event_date")
        start_time = args.get("start_time")
        end_time = args.get("end_time")
        name = args.get("name", "")

        if not event_date or not start_time or not end_time:
            return findings

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT name, start_time, end_time
                FROM events
                WHERE wedding_id = %s
                  AND event_date = %s
                  AND lower(name) <> lower(%s)
                  AND start_time IS NOT NULL
                  AND end_time IS NOT NULL
                  AND NOT (end_time <= %s::time OR start_time >= %s::time)
                """,
                (wedding_id, event_date, name, start_time, end_time),
            )
            for row in cur.fetchall():
                findings.append(
                    {
                        "kind": "event_clash",
                        "message": f"Overlaps with '{row['name']}' ({row['start_time']} - {row['end_time']}) on {event_date}.",
                    }
                )
        return findings

    def _check_guest_cap(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        event_id = args.get("event_id")
        vendor_id = args.get("vendor_id")
        if not event_id or not vendor_id:
            return findings

        with self.conn.cursor() as cur:
            cur.execute("SELECT name, guests_max FROM events WHERE id = %s AND wedding_id = %s", (event_id, wedding_id))
            ev = cur.fetchone()
            cur.execute("SELECT name, guest_cap FROM vendors WHERE id = %s AND wedding_id = %s", (vendor_id, wedding_id))
            vn = cur.fetchone()
            if ev and vn and ev["guests_max"] is not None and vn["guest_cap"] is not None:
                if vn["guest_cap"] < ev["guests_max"]:
                    findings.append(
                        {
                            "kind": "capacity_shortfall",
                            "message": f"Vendor '{vn['name']}' guest_cap ({vn['guest_cap']}) is less than '{ev['name']}' guests_max ({ev['guests_max']}).",
                        }
                    )
        return findings
