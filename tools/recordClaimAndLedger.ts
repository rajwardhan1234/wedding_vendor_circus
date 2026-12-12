import crypto from "node:crypto";
import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

function makeIdempotencyKey(...parts: string[]): string {
  return crypto.createHash("sha256").update(parts.join("|")).digest("hex");
}

const VALID_ATTRS: Record<string, string[]> = {
  vendor: ["vendor_quote", "payment_amount", "payment_status", "booking_status", "deadline"],
  event: ["guest_count", "event_date", "booking_status"],
  family: ["guest_count", "payment_amount"],
};

function validateClaim(entityType: string, attribute: string, value: string, unit: string) {
  const issues: string[] = [];
  const allowed = VALID_ATTRS[entityType] ?? [];
  if (!allowed.includes(attribute)) {
    issues.push(`Attribute '${attribute}' is incompatible with entityType '${entityType}'`);
  }
  if (attribute === "payment_amount" && !["₹", "INR", "rs"].includes(unit)) {
    issues.push(`payment_amount has unexpected unit '${unit}'`);
  }
  if (attribute === "guest_count" && !["pax", "person", "plates", "guests"].includes(unit)) {
    issues.push(`guest_count has unexpected unit '${unit}'`);
  }
  if (!value || value.trim() === "" || value.toLowerCase() === "unknown") {
    issues.push("Missing value");
  }
  return { isValid: issues.length === 0, issues };
}

export default {
  description:
    "Contextual Extraction -> Claim Validation -> Claim & Evidence Layer. Preserves valid claims and flags ambiguous ones.",
  inputSchema: z.object({
    familyId: z.string(),
    vendorId: z.string().optional(),
    entity: z.string().describe("Vendor or event name, e.g. 'Royal Catering' or 'Wedding'"),
    entityType: z.enum(["vendor", "event", "family"]),
    attribute: z.enum([
      "vendor_quote",
      "payment_amount",
      "payment_status",
      "guest_count",
      "event_date",
      "booking_status",
      "deadline",
    ]),
    value: z.string(),
    unit: z.string().describe("e.g. '₹', 'pax', 'plates', 'date', 'status'"),
    source: z.string().describe("Who said it, e.g. 'Father', 'Mother', 'Caterer'"),
    claimTime: z.string().describe("When it was said, e.g. '10:30 AM' or ISO timestamp"),
    condition: z.string().optional().describe("Optional condition/consequence, e.g. 'if ₹30k not paid by tomorrow, rate rises to ₹1350'"),
    rawText: z.string(),
  }),
  execute: async (args: any) => {
    const validation = validateClaim(args.entityType, args.attribute, args.value, args.unit);
    const status = validation.isValid ? "unverified" : "ambiguous";
    const idemKey = makeIdempotencyKey(args.familyId, args.source, args.attribute, args.rawText);

    const payload = {
      entity: args.entity,
      entityType: args.entityType,
      attribute: args.attribute,
      value: args.value,
      unit: args.unit,
      source: args.source,
      claimTime: args.claimTime,
      condition: args.condition ?? null,
      rawText: args.rawText,
      validationIssues: validation.issues,
    };

    const res = await pool.query(
      `INSERT INTO claims (family_id, vendor_id, claim_type, extracted_data, status, idempotency_key)
       VALUES ($1, $2, $3, $4::jsonb, $5, $6)
       ON CONFLICT (idempotency_key) DO NOTHING
       RETURNING id;`,
      [args.familyId, args.vendorId ?? null, args.attribute, JSON.stringify(payload), status, idemKey]
    );
    const claimId = res.rows[0]?.id ?? null;

    await pool.query(
      `INSERT INTO activity_ledger (family_id, actor, entity_type, entity_id, action, payload, idempotency_key)
       VALUES ($1, $2, 'claim', $3, 'CLAIM_VALIDATED', $4::jsonb, $5)
       ON CONFLICT (idempotency_key) DO NOTHING;`,
      [args.familyId, args.source, claimId, JSON.stringify(payload), makeIdempotencyKey("ledger", idemKey)]
    );

    return { status, claimId, validationIssues: validation.issues, idempotencyKey: idemKey };
  },
};
