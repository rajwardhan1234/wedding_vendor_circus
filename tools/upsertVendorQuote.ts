import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description: "Store a new or revised vendor quote and log QUOTE_REVISED to activity_ledger.",
  inputSchema: z.object({
    familyId: z.string(),
    vendorId: z.string(),
    amount: z.number(),
    rateType: z.enum(["flat", "per_plate", "per_hand", "per_hour", "verbal"]),
    quotedPax: z.number().int().optional(),
    isWritten: z.boolean().default(false),
    notes: z.string().default(""),
  }),
  execute: async ({ familyId, vendorId, amount, rateType, quotedPax, isWritten, notes }: any) => {
    await pool.query(
      `UPDATE vendor_quotes SET is_current = FALSE WHERE family_id = $1 AND vendor_id = $2 AND is_current = TRUE;`,
      [familyId, vendorId]
    );
    const res = await pool.query(
      `INSERT INTO vendor_quotes (family_id, vendor_id, amount, rate_type, quoted_pax, terms, is_written, is_current)
       VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, TRUE)
       RETURNING id;`,
      [familyId, vendorId, amount, rateType, quotedPax ?? null, JSON.stringify({ notes }), isWritten]
    );
    const quoteId = res.rows[0].id;
    await pool.query(
      `INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload)
       VALUES ($1, 'legislature', 'quote', $2, 'QUOTE_REVISED', $3::jsonb);`,
      [familyId, quoteId, JSON.stringify({ vendorId, amount, rateType, quotedPax })]
    );
    return { status: "ok", quoteId };
  },
};
