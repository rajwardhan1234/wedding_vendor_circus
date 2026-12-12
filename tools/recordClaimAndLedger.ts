import crypto from "node:crypto";
import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

function makeIdempotencyKey(...parts: string[]): string {
  return crypto.createHash("sha256").update(parts.join("|")).digest("hex");
}

export default {
  description: "Record an extracted claim and append an immutable event to activity_ledger.",
  inputSchema: z.object({
    familyId: z.string(),
    vendorId: z.string().optional(),
    claimType: z.enum(["quote", "payment", "schedule", "headcount", "deadline", "status"]),
    summary: z.string(),
    rawText: z.string(),
    senderName: z.string(),
  }),
  execute: async ({ familyId, vendorId, claimType, summary, rawText, senderName }: any) => {
    const idemKey = makeIdempotencyKey(familyId, senderName, claimType, rawText);
    const payload = { summary, raw_text: rawText, sender: senderName };
    const res = await pool.query(
      `INSERT INTO claims (family_id, vendor_id, claim_type, extracted_data, status, idempotency_key)
       VALUES ($1, $2, $3, $4::jsonb, 'unverified', $5)
       ON CONFLICT (idempotency_key) DO NOTHING
       RETURNING id;`,
      [familyId, vendorId ?? null, claimType, JSON.stringify(payload), idemKey]
    );
    const claimId = res.rows[0]?.id ?? null;
    await pool.query(
      `INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload, idempotency_key)
       VALUES ($1, $2, 'claim', $3, 'CLAIM_RECORDED', $4::jsonb, $5)
       ON CONFLICT (idempotency_key) DO NOTHING;`,
      [familyId, senderName, claimId, JSON.stringify(payload), makeIdempotencyKey("ledger", idemKey)]
    );
    return { status: "ok", claimId, idempotencyKey: idemKey };
  },
};
