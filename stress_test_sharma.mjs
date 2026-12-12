import { Pool } from "pg";
import recordClaimAndLedger from "./tools/recordClaimAndLedger.ts";
import runObsCheckers from "./tools/runObsCheckers.ts";
import getStatusSnapshot from "./tools/getStatusSnapshot.ts";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
const FID = "99999999-9999-9999-9999-999999999999";
const PHOTO_ID = "99999999-9999-9999-9999-999999999901";
const CATERER_ID = "99999999-9999-9999-9999-999999999902";
const VENUE_ID = "99999999-9999-9999-9999-999999999903";

async function seedSharmaFamily() {
  await pool.query(
    `INSERT INTO families (id, name, city, wedding_date)
     VALUES ($1, 'Sharma Family', 'Nagpur', '2027-02-18') ON CONFLICT (id) DO NOTHING;`,
    [FID]
  );
  await pool.query(
    `INSERT INTO events (id, family_id, name, event_date, venue, expected_guests)
     VALUES ('99999999-9999-9999-9999-999999999910', $1, 'Wedding', '2027-02-18', 'Royal Palace, Nagpur', 350)
     ON CONFLICT (id) DO NOTHING;`,
    [FID]
  );
  await pool.query(
    `INSERT INTO vendors (id, family_id, name, category, status, priority) VALUES
      ($2, $1, 'Raj Photography', 'photographer', 'pending_reply', 'high'),
      ($3, $1, 'Royal Catering', 'caterer', 'confirmed', 'high'),
      ($4, $1, 'Royal Palace', 'venue', 'confirmed', 'high')
     ON CONFLICT (id) DO NOTHING;`,
    [FID, PHOTO_ID, CATERER_ID, VENUE_ID]
  );
  await pool.query(
    `INSERT INTO vendor_quotes (family_id, vendor_id, amount, rate_type, quoted_pax, is_written, is_current)
     VALUES ($1, $2, 75000, 'flat', NULL, TRUE, TRUE), ($1, $3, 350, 'per_plate', 350, TRUE, TRUE);`,
    [FID, PHOTO_ID, CATERER_ID]
  );
  await pool.query(
    `INSERT INTO deadlines (family_id, vendor_id, title, due_at, priority, status)
     VALUES ($1, $2, 'Pay ₹20,000 pending advance to Raj Photography (temporary hold)', NOW() + INTERVAL '1 day', 'high', 'pending'),
            ($1, $3, 'Pay ₹30,000 advance to Royal Catering to hold rate', NOW() + INTERVAL '1 day', 'high', 'pending');`,
    [FID, PHOTO_ID, CATERER_ID]
  );
}

const messages = [
  { sender: "Father", vendorId: PHOTO_ID, type: "payment", text: "Photographer ko 20,000 advance de diya hai. Total package 80,000 ka final hua tha." },
  { sender: "Mother", vendorId: PHOTO_ID, type: "quote", text: "Photographer ka package 75,000 tha. Abhi tak koi payment nahi ki hai." },
  { sender: "Brother", vendorId: PHOTO_ID, type: "payment", text: "Maine kal Raj Photography ko 20,000 UPI kiye the. Transaction successful tha." },
  { sender: "Father", vendorId: PHOTO_ID, type: "payment", text: "Haan Raj wale ko hi diye the. Receipt baad mein bhej dunga." },
  { sender: "Mother", vendorId: PHOTO_ID, type: "status", text: "Raj Photography aur Royal Clicks same vendor hain kya? Dono ke numbers alag hain." },
  { sender: "Wedding Planner", vendorId: VENUE_ID, type: "headcount", text: "Venue booking 18 February ke liye confirmed hai. Catering headcount 350 diya gaya hai." },
  { sender: "Father", vendorId: CATERER_ID, type: "headcount", text: "Guest list abhi 420 ke around hai. Caterer ko 400 bata dena." },
  { sender: "Mother", vendorId: CATERER_ID, type: "headcount", text: "Nahi, final guest count 350 hi hai. Baaki tentative hain." },
  { sender: "Caterer", vendorId: CATERER_ID, type: "deadline", text: "As discussed, 400 plates minimum. Advance ₹30,000 required by tomorrow to hold the current rate." },
  { sender: "Brother", vendorId: VENUE_ID, type: "schedule", text: "Dad ne bola tha wedding 20 February ko shift ho sakti hai. Venue ko confirm mat karna abhi." },
  { sender: "Father", vendorId: VENUE_ID, type: "schedule", text: "Date change nahi hui hai. 18 February hi rakho." },
  { sender: "Photographer", vendorId: PHOTO_ID, type: "deadline", text: "Sir, pending advance ₹20,000 please pay today. Your booking is on temporary hold." },
];

await seedSharmaFamily();
for (const m of messages) {
  await recordClaimAndLedger.execute({
    familyId: FID,
    vendorId: m.vendorId,
    claimType: m.type,
    summary: m.text,
    rawText: m.text,
    senderName: m.sender,
  });
}

const obs = await runObsCheckers.execute({ familyId: FID });
const snap = await getStatusSnapshot.execute({ familyId: FID });
const claimCount = await pool.query(`SELECT COUNT(*) FROM claims WHERE family_id = $1;`, [FID]);

console.log("=== SHARMA FAMILY STRESS TEST ===");
console.log("Claims preserved (no overwrite):", claimCount.rows[0].count);
console.log("Vendors tracked:", snap.vendors.length);
console.log("Urgent deadlines caught by Obs:", obs.urgentDeadlines.length);
obs.urgentDeadlines.forEach((d) => console.log(" -", d.title));
await pool.end();
