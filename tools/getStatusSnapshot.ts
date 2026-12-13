import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description: "Fetch current events, vendors, payments, open conflicts, and pending deadlines.",
  inputSchema: z.object({ familyId: z.string() }),
  execute: async ({ familyId }: { familyId: string }) => {
    try {
      const [events, vendors, payments, conflicts, deadlines] = await Promise.all([
        pool.query(
          `SELECT name, event_date, start_time, end_time, venue, expected_guests, status
           FROM events WHERE family_id = $1
           ORDER BY event_date ASC NULLS LAST, start_time ASC NULLS LAST;`,
          [familyId]
        ),
        pool.query(
          `SELECT name, category, status, quote_amount, quote_unit, kind, paid_amt, unpaid_amt, payment_status, metadata
           FROM vendors WHERE family_id = $1
           ORDER BY CASE status WHEN 'unconfirmed' THEN 1 WHEN 'pending_reply' THEN 2 WHEN 'at_risk' THEN 3 ELSE 4 END;`,
          [familyId]
        ),
        pool.query(
          `SELECT v.name, p.amount, p.status FROM payments p JOIN vendors v ON v.id = p.vendor_id WHERE p.family_id = $1
           ORDER BY CASE p.status WHEN 'disputed' THEN 1 WHEN 'unconfirmed' THEN 2 ELSE 3 END;`,
          [familyId]
        ),
        pool.query(`SELECT conflict_type, severity, description FROM conflicts WHERE family_id = $1 AND status = 'open';`, [familyId]),
        pool.query(`SELECT title, due_at FROM deadlines WHERE family_id = $1 AND status = 'pending' ORDER BY due_at ASC;`, [familyId]),
      ]);
      return {
        events: events.rows,
        vendors: vendors.rows,
        payments: payments.rows,
        conflicts: conflicts.rows,
        deadlines: deadlines.rows,
      };
    } catch (err: any) {
      throw new Error(`getStatusSnapshot failed for family ${familyId}: ${err.message}`);
    }
  },
};
