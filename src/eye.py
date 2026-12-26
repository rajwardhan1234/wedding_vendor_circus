"""Eye: deterministic named queries returning exact numbers/records from Neon."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def _serialize(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return val


def _serialize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: _serialize(v) for k, v in dict(r).items()} for r in rows]


class Eye:
    """Executes named read-only queries against PostgreSQL."""

    def __init__(self, conn):
        self.conn = conn

    def run_query(
        self, wedding_id: str, command: str, args: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a named query and return structured data."""
        args = args or {}

        if command == "vendor_balance":
            return self._vendor_balance(wedding_id, args.get("vendor_name"))
        if command == "event_schedule":
            return self._event_schedule(
                wedding_id, args.get("event_name"), args.get("event_date")
            )
        if command == "vendor_list":
            return self._vendor_list(
                wedding_id, args.get("category"), args.get("booking_status")
            )
        if command == "payment_history":
            return self._payment_history(wedding_id, args.get("vendor_name"))
        if command == "wedding_summary":
            return self._wedding_summary(wedding_id)

        raise ValueError(f"Unknown Eye query command: {command!r}")

    def _vendor_balance(self, wedding_id: str, vendor_name: str | None) -> dict[str, Any]:
        with self.conn.cursor() as cur:
            if vendor_name:
                cur.execute(
                    """
                    SELECT vendor_id::text, vendor_name, quote_amount, quote_type,
                           confirmed_paid, unverified_paid, remaining
                    FROM vendor_balances
                    WHERE wedding_id = %s AND lower(vendor_name) = lower(%s)
                    """,
                    (wedding_id, vendor_name),
                )
            else:
                cur.execute(
                    """
                    SELECT vendor_id::text, vendor_name, quote_amount, quote_type,
                           confirmed_paid, unverified_paid, remaining
                    FROM vendor_balances
                    WHERE wedding_id = %s
                    ORDER BY vendor_name
                    """,
                    (wedding_id,),
                )
            rows = _serialize_rows(cur.fetchall())
        return {"query": "vendor_balance", "rows": rows}

    def _event_schedule(
        self, wedding_id: str, event_name: str | None, event_date: str | None
    ) -> dict[str, Any]:
        clauses = ["wedding_id = %s"]
        params: list[Any] = [wedding_id]
        if event_name:
            clauses.append("lower(name) = lower(%s)")
            params.append(event_name)
        if event_date:
            clauses.append("event_date = %s")
            params.append(event_date)

        sql = f"""
            SELECT id::text, name, event_date, start_time, end_time, venue,
                   guests_min, guests_max, status
            FROM events
            WHERE {' AND '.join(clauses)}
            ORDER BY event_date NULLS LAST, start_time NULLS LAST, name
        """
        with self.conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = _serialize_rows(cur.fetchall())
        return {"query": "event_schedule", "rows": rows}

    def _vendor_list(
        self, wedding_id: str, category: str | None, booking_status: str | None
    ) -> dict[str, Any]:
        clauses = ["wedding_id = %s"]
        params: list[Any] = [wedding_id]
        if category:
            clauses.append("lower(category) = lower(%s)")
            params.append(category)
        if booking_status:
            clauses.append("booking_status = %s")
            params.append(booking_status)

        sql = f"""
            SELECT id::text, name, category, quote_amount, quote_type,
                   is_written, guest_cap, budget, booking_status, hold_expires_at, notes
            FROM vendors
            WHERE {' AND '.join(clauses)}
            ORDER BY name
        """
        with self.conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = _serialize_rows(cur.fetchall())
        return {"query": "vendor_list", "rows": rows}

    def _payment_history(self, wedding_id: str, vendor_name: str | None) -> dict[str, Any]:
        with self.conn.cursor() as cur:
            if vendor_name:
                cur.execute(
                    """
                    SELECT p.id::text, v.name AS vendor_name, m.name AS paid_by,
                           p.amount, p.status, p.reference, p.method, p.paid_on, p.created_at
                    FROM payments p
                    JOIN vendors v ON v.id = p.vendor_id
                    JOIN members m ON m.id = p.paid_by
                    WHERE p.wedding_id = %s AND lower(v.name) = lower(%s)
                    ORDER BY p.created_at DESC
                    """,
                    (wedding_id, vendor_name),
                )
            else:
                cur.execute(
                    """
                    SELECT p.id::text, v.name AS vendor_name, m.name AS paid_by,
                           p.amount, p.status, p.reference, p.method, p.paid_on, p.created_at
                    FROM payments p
                    JOIN vendors v ON v.id = p.vendor_id
                    JOIN members m ON m.id = p.paid_by
                    WHERE p.wedding_id = %s
                    ORDER BY p.created_at DESC
                    """,
                    (wedding_id,),
                )
            rows = _serialize_rows(cur.fetchall())
        return {"query": "payment_history", "rows": rows}

    def _wedding_summary(self, wedding_id: str) -> dict[str, Any]:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT id::text, name, wedding_date, venue, city FROM wedding WHERE id = %s",
                (wedding_id,),
            )
            wedding_row = cur.fetchone()
            cur.execute(
                "SELECT count(*) AS cnt FROM events WHERE wedding_id = %s AND status <> 'cancelled'",
                (wedding_id,),
            )
            event_count = cur.fetchone()["cnt"]
            cur.execute(
                "SELECT count(*) AS cnt FROM vendors WHERE wedding_id = %s AND booking_status <> 'cancelled'",
                (wedding_id,),
            )
            vendor_count = cur.fetchone()["cnt"]
            cur.execute(
                """
                SELECT COALESCE(SUM(confirmed_paid), 0) AS total_confirmed_paid,
                       COALESCE(SUM(unverified_paid), 0) AS total_unverified_paid
                FROM vendor_balances
                WHERE wedding_id = %s
                """,
                (wedding_id,),
            )
            totals = cur.fetchone()

        return {
            "query": "wedding_summary",
            "wedding": _serialize_rows([wedding_row])[0] if wedding_row else None,
            "event_count": event_count,
            "vendor_count": vendor_count,
            "total_confirmed_paid": float(totals["total_confirmed_paid"]),
            "total_unverified_paid": float(totals["total_unverified_paid"]),
        }
