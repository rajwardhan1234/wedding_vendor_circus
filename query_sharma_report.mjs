import { Pool } from "pg";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
const FID = "99999999-9999-9999-9999-999999999999";

const claims = await pool.query(
  "SELECT claim_type, extracted_data FROM claims WHERE family_id = $1;",
  [FID]
);
const quotes = await pool.query(
  "SELECT v.name, q.amount, q.quoted_pax FROM vendor_quotes q JOIN vendors v ON v.id = q.vendor_id WHERE q.family_id = $1;",
  [FID]
);

const res = await fetch("http://localhost:11434/api/chat", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    model: "qwen3:1.7b",
    think: false,
    stream: false,
    messages: [
      {
        role: "system",
        content:
          "For every claim, identify: entity, attribute (vendor_quote, payment_amount, payment_status, guest_count, event_date, booking_status), value, unit, status (unverified/disputed/ambiguous). Do not infer missing values. Flag ambiguous mappings.",
      },
      {
        role: "user",
        content: JSON.stringify({ existing_quotes: quotes.rows, claims: claims.rows }),
      },
    ],
  }),
});

const data = await res.json();
console.log(data.message.content);
await pool.end();
