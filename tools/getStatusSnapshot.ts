import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description: "Fetch current vendors, payments, open conflicts, and pending deadlines.",
  inputSchema: z.object({ familyId: z.string() }),
  execute: async ({ familyId }: { familyId: string }) => {
    const [vendors, payments, conflicts, deadlines] = await Promise.all([
      pool.query(`SELECT name, category, status, priority FROM vendors WHERE family_id = $1;`, [familyId]),
      pool.query(`SELECT v.name, p.amount, p.status FROM payments p JOIN vendors v ON v.id = p.vendor_id WHERE p.family_id = $1;`, [familyId]),
      pool.query(`SELECT conflict_type, severity, description FROM conflicts WHERE family_id = $1 AND status = 'open';`, [familyId]),
      pool.query(`SELECT title, due_at FROM deadlines WHERE family_id = $1 AND status = 'pending' ORDER BY due_at ASC;`, [familyId]),
    ]);
    return { vendors: vendors.rows, payments: payments.rows, conflicts: conflicts.rows, deadlines: deadlines.rows };
  },
};
