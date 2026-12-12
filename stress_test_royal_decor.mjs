import { Pool } from "pg";
import recordClaimAndLedger from "./tools/recordClaimAndLedger.ts";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
const FID = "88888888-8888-8888-8888-888888888888";
const ROYAL_DECOR_ID = "88888888-8888-8888-8888-888888888801";

await pool.query(
  `INSERT INTO families (id, name, city) VALUES ($1, 'Royal Decor Test Family', 'Lucknow') ON CONFLICT (id) DO NOTHING;`,
  [FID]
);
await pool.query(
  `INSERT INTO vendors (id, family_id, name, category, status, priority)
   VALUES ($1, $2, 'Royal Decorators', 'decorator', 'unconfirmed', 'high') ON CONFLICT (id) DO NOTHING;`,
  [ROYAL_DECOR_ID, FID]
);
await pool.query(
  `INSERT INTO vendor_quotes (family_id, vendor_id, amount, rate_type, terms, is_written, is_current)
   VALUES ($1, $2, 60000, 'flat', '{"advance_required": 15000}'::jsonb, TRUE, TRUE);`,
  [FID, ROYAL_DECOR_ID]
);

const msgs = [
  { source: "Brother", attr: "payment_amount", val: "15000", unit: "₹", text: "Maine Royal Decorators ko ₹15,000 UPI kar diye. Transaction successful dikha raha hai." },
  { source: "Brother", attr: "payment_amount", val: "15000", unit: "₹", text: "Maine Royal Decorators ko ₹15,000 UPI kar diye. Transaction successful dikha raha hai." }, // duplicate forward
  { source: "Father",  attr: "booking_status", val: "confirm_requested", unit: "status", text: "Haan, payment ho gaya hai. Booking confirm kar do." },
  { source: "Vendor",  attr: "payment_status", val: "not_received", unit: "status", text: "Humein abhi tak koi advance receive nahi hua." },
  { source: "Brother", attr: "payment_status", val: "reversed", unit: "status", text: "Abhi bank app mein transaction reversed dikha raha hai. Amount account mein wapas aa gaya." },
  { source: "Mother",  attr: "payment_status", val: "pending_confirmation", unit: "status", text: "Toh abhi payment pending hi hai na? Dobara bhejne se pehle confirm karna." },
];

for (let i = 0; i < msgs.length; i++) {
  const m = msgs[i];
  const res = await recordClaimAndLedger.execute({
    familyId: FID,
    vendorId: ROYAL_DECOR_ID,
    entity: "Royal Decorators",
    entityType: "vendor",
    attribute: m.attr,
    value: m.val,
    unit: m.unit,
    source: m.source,
    claimTime: `msg-${i + 1}`,
    rawText: m.text,
  });
  console.log(`Msg ${i + 1} (${m.source}): status=${res.status}, claimId=${res.claimId ?? "DEDUPED"}`);
}

const totalClaims = await pool.query(`SELECT COUNT(*) FROM claims WHERE family_id = $1;`, [FID]);
const totalPayments = await pool.query(`SELECT COUNT(*) FROM payments WHERE family_id = $1;`, [FID]);
console.log("Total unique claims stored:", totalClaims.rows[0].count, "(expected 5, since Msg 2 is duplicate)");
console.log("Confirmed payments in DB:", totalPayments.rows[0].count, "(expected 0 — HITL/proof required)");
await pool.end();
