import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description: "Execute a family-approved action (confirm payment or send Hinglish vendor message). Requires HITL approval.",
  inputSchema: z.object({
    familyId: z.string(),
    actionType: z.enum(["confirm_payment", "send_vendor_message", "resolve_conflict"]),
    details: z.string(),
  }),
  execute: async ({ familyId, actionType, details }: any) => {
    await pool.query(
      `INSERT INTO activity_ledger (family_id, actor, entity_type, action, payload)
       VALUES ($1, 'executor', 'approval', $2, $3::jsonb);`,
      [familyId, `EXECUTED_${actionType.toUpperCase()}`, JSON.stringify({ details })]
    );
    return { status: "executed", actionType, details };
  },
};
