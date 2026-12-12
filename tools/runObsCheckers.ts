import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description: "Run deterministic SQL checkers for double payments and expiring deadlines.",
  inputSchema: z.object({ familyId: z.string() }),
  execute: async ({ familyId }: { familyId: string }) => {
    const dupPayments = await pool.query(
      `SELECT v.name, p.amount, COUNT(*) AS cnt
       FROM payments p JOIN vendors v ON v.id = p.vendor_id
       WHERE p.family_id = $1 GROUP BY v.name, p.amount HAVING COUNT(*) > 1;`,
      [familyId]
    );
    const deadlines = await pool.query(
      `SELECT d.title, d.due_at, v.name
       FROM deadlines d LEFT JOIN vendors v ON v.id = d.vendor_id
       WHERE d.family_id = $1 AND d.status = 'pending' AND d.due_at <= NOW() + INTERVAL '3 days';`,
      [familyId]
    );
    return { doublePayments: dupPayments.rows, urgentDeadlines: deadlines.rows };
  },
};
