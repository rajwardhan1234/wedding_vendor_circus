import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description:
    "Suggestion Manager: ONLY run when the family explicitly asks for suggestions/solutions to resolve open conflicts.",
  inputSchema: z.object({
    familyId: z.string(),
    focusConflictType: z.string().optional().describe("Optional filter, e.g. 'schedule_clash' or 'double_payment'"),
  }),
  execute: async ({ familyId, focusConflictType }: any) => {
    const res = await pool.query(
      `SELECT id, conflict_type, severity, description
       FROM conflicts
       WHERE family_id = $1 AND status = 'open'
         AND ($2::text IS NULL OR conflict_type = $2)
       ORDER BY created_at DESC LIMIT 10;`,
      [familyId, focusConflictType ?? null]
    );

    return {
      openConflicts: res.rows,
      guidance:
        "Propose 2-3 practical, low-friction resolution options for each conflict (e.g., extend vendor hours vs. adjust event timing; verify UPI UTR before re-paying). Require HITL approval before executing.",
    };
  },
};
