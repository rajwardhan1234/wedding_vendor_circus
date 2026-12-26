"""FL (Frontal Lobe): deterministic duplicate, clash, capacity, curfew, and budget checks."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


def _event_window(event_date: Any, start_time: Any, end_time: Any) -> tuple[datetime, datetime] | None:
    """Build (start_dt, end_dt) treating end_time <= start_time as next day."""
    if not event_date or not start_time or not end_time:
        return None
    d = event_date if hasattr(event_date, "year") else datetime.fromisoformat(str(event_date)).date()
    st = start_time if hasattr(start_time, "hour") else datetime.strptime(str(start_time)[:5], "%H:%M").time()
    et = end_time if hasattr(end_time, "hour") else datetime.strptime(str(end_time)[:5], "%H:%M").time()
    start_dt = datetime.combine(d, st)
    end_dt = datetime.combine(d, et)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


def _curfew_exceeded(start_time: Any, end_time: Any, curfew_time: Any) -> bool:
    """Return True if an event ending at end_time (possibly next day) runs past curfew_time."""
    if end_time is None or curfew_time is None:
        return False
    end_str = str(end_time)[:5]
    curfew_str = str(curfew_time)[:5]
    if start_time is not None:
        start_str = str(start_time)[:5]
        if end_str <= start_str:
            # Crosses midnight -> always past any same-evening curfew
            return True
    return end_str > curfew_str


class FL:
    """Runs deterministic checks on proposals and query results."""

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

        for ch in proposal.get("changes") or []:
            if ch.get("old") is not None and str(ch.get("old")) != str(ch.get("new")):
                findings.append(
                    {
                        "kind": "changed_value",
                        "message": f"{ch['field']}: {ch['old']} -> {ch['new']}",
                    }
                )

        if command == "record_payment":
            findings.extend(self._check_payment(wedding_id, args))
        elif command in ("create_event", "update_event"):
            findings.extend(self._check_event_clash(wedding_id, args))
            findings.extend(self._check_event_curfews(wedding_id, args))
        elif command in ("create_vendor", "update_vendor"):
            findings.extend(self._check_vendor_constraints(wedding_id, args))
        elif command == "link_event_vendor":
            findings.extend(self._check_link_event_vendor(wedding_id, args))

        return findings

    def _check_vendor_constraints(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        vendor_name = args.get("name", "Vendor")
        curfew = args.get("curfew_time")
        guest_cap = args.get("guest_cap")
        event_names = list(args.get("events") or [])

        # Gather linked events from args["events"] or existing event_vendors rows
        linked_events: list[dict[str, Any]] = []
        with self.conn.cursor() as cur:
            if event_names:
                for ev_name in event_names:
                    cur.execute(
                        "SELECT id, name, start_time, end_time, guests_max FROM events WHERE wedding_id = %s AND lower(name) = lower(%s)",
                        (wedding_id, ev_name),
                    )
                    ev = cur.fetchone()
                    if ev:
                        linked_events.append(dict(ev))
            else:
                cur.execute(
                    """
                    SELECT e.id, e.name, e.start_time, e.end_time, e.guests_max
                    FROM event_vendors ev
                    JOIN events e ON e.id = ev.event_id
                    JOIN vendors v ON v.id = ev.vendor_id
                    WHERE v.wedding_id = %s AND lower(v.name) = lower(%s)
                    """,
                    (wedding_id, vendor_name),
                )
                linked_events = [dict(r) for r in cur.fetchall()]

        if curfew:
            for ev in linked_events:
                if _curfew_exceeded(ev.get("start_time"), ev.get("end_time"), curfew):
                    end_str = str(ev["end_time"])[:5]
                    findings.append(
                        {
                            "kind": "curfew_conflict",
                            "message": f"'{vendor_name}' has a curfew at {str(curfew)[:5]}, but '{ev['name']}' ends at {end_str}.",
                        }
                    )

        if guest_cap is not None:
            if not linked_events:
                findings.append(
                    {
                        "kind": "capacity_unchecked",
                        "message": f"Vendor '{vendor_name}' has guest_cap ({guest_cap}), but no events are linked yet: capacity not checked yet.",
                    }
                )
            else:
                for ev in linked_events:
                    if ev.get("guests_max") is not None and guest_cap < ev["guests_max"]:
                        findings.append(
                            {
                                "kind": "capacity_shortfall",
                                "message": f"Vendor '{vendor_name}' guest_cap ({guest_cap}) is less than '{ev['name']}' guests_max ({ev['guests_max']}).",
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
                    SELECT p.amount, p.status, p.paid_on, p.created_at::date AS recorded_on, m.name AS paid_by
                    FROM payments p JOIN members m ON m.id = p.paid_by
                    WHERE p.vendor_id = %s AND p.amount = %s AND p.status <> 'reversed'
                      AND COALESCE(p.paid_on, p.created_at::date)
                          BETWEEN COALESCE(%s::date, CURRENT_DATE) - 7 AND COALESCE(%s::date, CURRENT_DATE) + 7
                    ORDER BY p.created_at DESC LIMIT 3
                    """,
                    (vendor_id, amount, paid_on, paid_on),
                )
                for r in cur.fetchall():
                    when = r["paid_on"] or r["recorded_on"]
                    findings.append(
                        {
                            "kind": "duplicate_payment",
                            "message": f"{r['paid_by']} already recorded {amount} INR to this vendor on {when} "
                            f"({r['status']}). Is this the same payment? Reply 'no' if it is.",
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
        win = _event_window(args.get("event_date"), args.get("start_time"), args.get("end_time"))
        if not win:
            return findings
        new_start, new_end = win
        name = args.get("name", "")
        venue = args.get("venue")

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, event_date, start_time, end_time, venue
                FROM events
                WHERE wedding_id = %s
                  AND lower(name) <> lower(%s)
                  AND status <> 'cancelled'
                  AND event_date IS NOT NULL
                  AND start_time IS NOT NULL
                  AND end_time IS NOT NULL
                """,
                (wedding_id, name),
            )
            candidates = cur.fetchall()

            # Check shared vendors if this event already exists
            cur.execute(
                """
                SELECT ev2.event_id
                FROM events e1
                JOIN event_vendors ev1 ON ev1.event_id = e1.id
                JOIN event_vendors ev2 ON ev2.vendor_id = ev1.vendor_id AND ev2.event_id <> e1.id
                WHERE e1.wedding_id = %s AND lower(e1.name) = lower(%s)
                """,
                (wedding_id, name),
            )
            shared_vendor_event_ids = {r["event_id"] for r in cur.fetchall()}

        for row in candidates:
            other_win = _event_window(row["event_date"], row["start_time"], row["end_time"])
            if not other_win:
                continue
            o_start, o_end = other_win
            if not (new_end <= o_start or new_start >= o_end):
                same_venue = bool(venue and row.get("venue") and venue.strip().lower() == row["venue"].strip().lower())
                shares_vendor = row["id"] in shared_vendor_event_ids
                if same_venue or shares_vendor:
                    findings.append(
                        {
                            "kind": "event_clash",
                            "message": f"Overlaps with '{row['name']}' ({row['start_time']} - {row['end_time']}) on {row['event_date']} (shared venue/vendor).",
                        }
                    )
                else:
                    findings.append(
                        {
                            "kind": "event_overlap_info",
                            "message": f"Runs at the same time as '{row['name']}' ({row['start_time']} - {row['end_time']}) on {row['event_date']} (different venues).",
                        }
                    )
        return findings

    def _check_event_curfews(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        end_time = args.get("end_time")
        start_time = args.get("start_time")
        name = args.get("name", "")
        if not end_time or not name:
            return findings

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.name AS vendor_name, v.curfew_time
                FROM event_vendors ev
                JOIN events e ON e.id = ev.event_id
                JOIN vendors v ON v.id = ev.vendor_id
                WHERE e.wedding_id = %s
                  AND lower(e.name) = lower(%s)
                  AND v.curfew_time IS NOT NULL
                """,
                (wedding_id, name),
            )
            for row in cur.fetchall():
                if _curfew_exceeded(start_time, end_time, row["curfew_time"]):
                    findings.append(
                        {
                            "kind": "curfew_conflict",
                            "message": f"'{row['vendor_name']}' has a curfew at {str(row['curfew_time'])[:5]}, but '{name}' ends at {str(end_time)[:5]}.",
                        }
                    )
        return findings

    def _check_link_event_vendor(self, wedding_id: str, args: dict[str, Any]) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        event_id = args.get("event_id")
        vendor_id = args.get("vendor_id")
        if not event_id or not vendor_id:
            return findings

        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT name, start_time, end_time, guests_max FROM events WHERE id = %s AND wedding_id = %s",
                (event_id, wedding_id),
            )
            ev = cur.fetchone()
            cur.execute(
                "SELECT name, guest_cap, curfew_time FROM vendors WHERE id = %s AND wedding_id = %s",
                (vendor_id, wedding_id),
            )
            vn = cur.fetchone()
            if ev and vn:
                if ev["guests_max"] is not None and vn["guest_cap"] is not None:
                    if vn["guest_cap"] < ev["guests_max"]:
                        findings.append(
                            {
                                "kind": "capacity_shortfall",
                                "message": f"Vendor '{vn['name']}' guest_cap ({vn['guest_cap']}) is less than '{ev['name']}' guests_max ({ev['guests_max']}).",
                            }
                        )
                if vn.get("curfew_time") is not None and _curfew_exceeded(ev.get("start_time"), ev.get("end_time"), vn["curfew_time"]):
                    findings.append(
                        {
                            "kind": "curfew_conflict",
                            "message": f"'{vn['name']}' has a curfew at {str(vn['curfew_time'])[:5]}, but '{ev['name']}' ends at {str(ev['end_time'])[:5]}.",
                        }
                    )
        return findings

    def check_query_conflicts(
        self, wedding_id: str, query_result: dict[str, Any]
    ) -> list[dict[str, str]]:
        """Surface conflicts relevant to an Eye query result."""
        findings: list[dict[str, str]] = []
        qname = query_result.get("query")

        if qname in ("vendor_balance", "wedding_summary"):
            if qname == "vendor_balance":
                for row in query_result.get("rows", []):
                    if (row.get("unverified_paid") or 0) > 0:
                        findings.append(
                            {
                                "kind": "unverified_payment",
                                "message": f"{row['vendor_name']} has {row['unverified_paid']} INR in unverified payments.",
                            }
                        )
                    if row.get("remaining") is not None and row["remaining"] < 0:
                        findings.append(
                            {
                                "kind": "overpaid",
                                "message": f"{row['vendor_name']} is overpaid by {abs(row['remaining'])} INR.",
                            }
                        )
            else:
                if (query_result.get("total_unverified_paid") or 0) > 0:
                    findings.append(
                        {
                            "kind": "unverified_payment",
                            "message": f"There are {query_result['total_unverified_paid']} INR in unverified payments pending confirmation.",
                        }
                    )

        if qname == "event_schedule":
            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT e.name AS event_name, e.guests_max, v.name AS vendor_name, v.guest_cap
                    FROM event_vendors ev
                    JOIN events e ON e.id = ev.event_id
                    JOIN vendors v ON v.id = ev.vendor_id
                    WHERE e.wedding_id = %s
                      AND e.guests_max IS NOT NULL
                      AND v.guest_cap IS NOT NULL
                      AND v.guest_cap < e.guests_max
                    """,
                    (wedding_id,),
                )
                for r in cur.fetchall():
                    findings.append(
                        {
                            "kind": "capacity_shortfall",
                            "message": f"Vendor '{r['vendor_name']}' guest_cap ({r['guest_cap']}) is less than '{r['event_name']}' guests_max ({r['guests_max']}).",
                        }
                    )

        elif qname == "vendor_list":
            for row in query_result.get("rows", []):
                if row.get("quote_amount") is not None and row.get("is_written") is False:
                    findings.append(
                        {
                            "kind": "verbal_quote",
                            "message": f"{row['name']} has only a verbal quote ({row['quote_amount']} INR); no written quote yet.",
                        }
                    )
                if row.get("hold_expires_at"):
                    findings.append(
                        {
                            "kind": "hold_expiring",
                            "message": f"{row['name']} hold/confirmation expires at {row['hold_expires_at']}.",
                        }
                    )

        elif qname == "payment_history":
            for row in query_result.get("rows", []):
                if row.get("status") in ("unverified", "disputed"):
                    findings.append(
                        {
                            "kind": f"{row['status']}_payment",
                            "message": f"Payment of {row['amount']} INR to {row['vendor_name']} is {row['status']}.",
                        }
                    )

        return findings
