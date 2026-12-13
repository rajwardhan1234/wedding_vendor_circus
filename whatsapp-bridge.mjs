import "./env-loader.mjs";
import makeWASocket, { useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion } from "@whiskeysockets/baileys";
import qrcode from "qrcode-terminal";
import { Pool } from "pg";
import * as chrono from "chrono-node";
import Fuse from "fuse.js";
import { z } from "zod";
import getStatusSnapshot from "./tools/getStatusSnapshot.ts";
import recordClaimAndLedger from "./tools/recordClaimAndLedger.ts";
import runObsCheckers from "./tools/runObsCheckers.ts";
import upsertVendorQuote from "./tools/upsertVendorQuote.ts";
import upsertEventAndCheckClash from "./tools/upsertEventAndCheckClash.ts";
import evaluatePricingRules from "./tools/evaluatePricingRules.ts";
import { semanticClassify } from "./semantic-layer.mjs";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
const OLLAMA_URL = process.env.OLLAMA_URL || "http://localhost:11434/api/chat";
const GEMINI_API_KEY = process.env.GEMINI_API_KEY || "";
const GEMINI_MODEL = process.env.GEMINI_MODEL || "gemini-3.5-flash-lite";
const SPEAKER_MODEL = process.env.OLLAMA_MODEL || "gemma3:4b";
const JSON_MODEL = "qwen3:4b-instruct";
const DEFAULT_FAMILY_ID = "11111111-1111-1111-1111-111111111111";
const chatFamilyMap = new Map();
const activeGroups = new Set();
const pendingUpdates = new Map(); // HITL confirmation per chatId
const recentChatHistory = new Map(); // Last 5 messages per chatId for context

async function createNewWeddingThread(chatId, weddingName) {
  const res = await pool.query(
    `INSERT INTO families (name, city) VALUES ($1, 'TBD') RETURNING id;`,
    [weddingName || "New Wedding"]
  );
  const newId = res.rows[0].id;
  chatFamilyMap.set(chatId, newId);
  return newId;
}

async function getWeddingState(familyId) {
  const [fRes, evRes, vRes, dlRes, cRes] = await Promise.all([
    pool.query(`SELECT name FROM families WHERE id = $1;`, [familyId]),
    pool.query(`SELECT name, event_date, start_time, end_time, venue, expected_guests, status FROM events WHERE family_id = $1 ORDER BY created_at ASC;`, [familyId]),
    pool.query(`SELECT name, category, description, status, quote_amount, quote_unit, kind, is_written, paid_amt, unpaid_amt, payment_status, metadata FROM vendors WHERE family_id = $1 ORDER BY created_at ASC;`, [familyId]),
    pool.query(`SELECT title, due_at, status FROM deadlines WHERE family_id = $1 AND status = 'pending' ORDER BY due_at ASC;`, [familyId]),
    pool.query(`SELECT conflict_type, severity, description FROM conflicts WHERE family_id = $1 AND status = 'open';`, [familyId]),
  ]);
  const events = {};
  for (const r of evRes.rows) events[r.name] = r;
  const vendors = {};
  for (const r of vRes.rows) vendors[r.name] = r;
  return {
    family_name: fRes.rows[0]?.name || "Wedding",
    state: { vendors, events, deadlines: dlRes.rows, conflicts: cRes.rows },
  };
}

async function callOllama(systemPrompt, userPrompt, formatJson = false, model = SPEAKER_MODEL) {
  if (GEMINI_API_KEY) {
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent?key=${GEMINI_API_KEY}`;
    const body = {
      systemInstruction: { parts: [{ text: systemPrompt }] },
      contents: [{ role: "user", parts: [{ text: userPrompt }] }],
    };
    if (formatJson) body.generationConfig = { responseMimeType: "application/json" };
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`Gemini error: ${res.status}`);
    const data = await res.json();
    return data.candidates?.[0]?.content?.parts?.[0]?.text || "";
  }

  const body = {
    model,
    think: false,
    stream: false,
    messages: [
      { role: "system", content: systemPrompt },
      { role: "user", content: userPrompt },
    ],
  };
  if (formatJson) body.format = "json";

  const res = await fetch(OLLAMA_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`Ollama error: ${res.status}`);
  const data = await res.json();
  return data.message?.content || "";
}

function normalizeIndianNumbers(text) {
  return text
    .replace(/(\d+(?:\.\d+)?)\s*k\b/gi, (_, n) => String(Math.round(parseFloat(n) * 1000)))
    .replace(/(\d+(?:\.\d+)?)\s*(?:lakh|lac)s?\b/gi, (_, n) => String(Math.round(parseFloat(n) * 100000)))
    .replace(/(\d),(\d)/g, "$1$2");
}

function canonicalizeVendor(entity, knownVendors) {
  const aliases = {
    hotel: "Hotel Kesar Inn",
    room: "Hotel Kesar Inn",
    rooms: "Hotel Kesar Inn",
    decorator: "Gulmohar Decor",
    decor: "Gulmohar Decor",
    caterer: "Annapurna Caterers",
    catering: "Annapurna Caterers",
    photographer: "Shutterbug Studio",
    photo: "Shutterbug Studio",
    tent: "Raunak Tent House",
    lights: "Roshni Lights",
    light: "Roshni Lights",
    dj: "DJ Vicky",
  };
  const lower = (entity || "").toLowerCase().trim();
  if (aliases[lower]) return aliases[lower];
  if (knownVendors.length > 0) {
    const fuse = new Fuse(knownVendors, { threshold: 0.4 });
    const hits = fuse.search(entity || "");
    if (hits.length > 0) return hits[0].item;
  }
  return entity;
}

async function extractAndClassify(familyId, rawText, history = []) {
  const text = normalizeIndianNumbers(rawText);
  // 1. Semantic Layer (bge-small-en-v1.5): resolves synonyms & currency/headcount guard
  const sem = await semanticClassify(text);
  // 2. Fetch known events & vendors from wedding_state JSONB
  const { state } = await getWeddingState(familyId);
  const knownEvents = Object.keys(state.events || {});
  const knownVendors = Object.keys(state.vendors || {});

  // 3. Data Extraction (qwen3:4b-instruct) with Few-Shot Hinglish examples
  const extractRaw = await callOllama(
    `Extract JSON. Semantic attribute is "${sem.semanticAttribute}".
Examples:
- "update guest count to 450" -> {"entity":"Wedding","entityType":"event","value":"450","unit":"pax","condition":""}
- "We need 30 hotel rooms" -> {"entity":"Hotel Kesar Inn","entityType":"accommodation","value":"30","unit":"rooms","condition":""}
- "Decorator ko 25000 UPI kiye" -> {"entity":"Gulmohar Decor","entityType":"vendor","value":"25000","unit":"₹","condition":""}
- "adv given 20000 to caterer" -> {"entity":"Annapurna Caterers","entityType":"vendor","value":"20000","unit":"₹","condition":""}
Pick "entity" from knownEvents (${JSON.stringify(knownEvents)}) or knownVendors (${JSON.stringify(knownVendors)}) using Recent Chat if general. Return ONLY JSON: {"entity":"string","entityType":"vendor"|"event"|"family"|"accommodation","value":"string","unit":"string","condition":"string"}`,
    JSON.stringify({ text, recentChat: history, semanticHint: sem }),
    true,
    JSON_MODEL
  );
  const ExtractedSchema = z.object({
    entity: z.string().default("General"),
    entityType: z.enum(["vendor", "event", "family", "accommodation"]).default("vendor"),
    attribute: z.enum(["vendor_quote", "payment_amount", "payment_status", "guest_count", "event_date", "booking_status", "deadline", "room_count"]).default(sem.semanticAttribute),
    value: z.union([z.string(), z.number()]).transform(String).default(text),
    unit: z.string().default("status"),
    condition: z.string().default(""),
    eventDate: z.string().default(""),
    startTime: z.string().default(""),
    endTime: z.string().default(""),
    venue: z.string().default(""),
  });

  let ext = { entity: "General", entityType: "vendor", attribute: sem.semanticAttribute, value: text, unit: "status", condition: "", eventDate: "", startTime: "", endTime: "", venue: "" };
  try {
    const parsed = ExtractedSchema.safeParse(JSON.parse(extractRaw));
    if (parsed.success) ext = parsed.data;
  } catch {}
  if (["vendor_quote", "payment_amount", "guest_count", "room_count"].includes(ext.attribute) && !/\d/.test(ext.value)) {
    const m = text.replace(/(\d+)\s*[–-]\s*(\d+)/g, "$2").match(/\b(\d{1,7})\b/);
    if (m) ext.value = m[1];
  }
  if (sem.hasCurrency && ext.attribute === "guest_count") ext.attribute = "payment_amount";
  if (sem.hasHeadcountWord && !sem.hasCurrency) ext.attribute = "guest_count";
  if (ext.entityType === "vendor" || ext.entityType === "accommodation") {
    ext.entity = canonicalizeVendor(ext.entity, knownVendors);
  }
  return { sem, ext };
}

async function dbUpdater(familyId, sender, text, ext) {
  const normText = normalizeIndianNumbers(text).replace(/(\d+)\s*[–-]\s*(\d+)/g, "$2");
  const valStr = String(ext.value).replace(/(\d+)\s*[–-]\s*(\d+)/g, "$2");
  let numVal = parseFloat(valStr.replace(/[^\d.]/g, ""));
  if (isNaN(numVal)) {
    const fallbackNum = normText.match(/\b(\d{2,7})\b/);
    if (fallbackNum) numVal = parseFloat(fallbackNum[1]);
  }
  const isDelta = /\b(add|more|extra|increase|aur|\+)\b/i.test(text);
  const isConfirm = /\b(confirm|confirmed|approve|approved|book|booked|final|lock|done)\b/i.test(text + " " + ext.value);

  await pool.query(`INSERT INTO families (id, name, city) VALUES ($1, 'Wedding', 'TBD') ON CONFLICT (id) DO NOTHING;`, [familyId]);

  if (ext.attribute === "event_date" || ext.eventDate || ext.startTime || ext.endTime) {
    const parsedDate = chrono.parseDate(ext.eventDate || String(ext.value)) || chrono.parseDate(text);
    const isoDate = parsedDate ? parsedDate.toISOString().slice(0, 10) : "2027-02-15";
    await upsertEventAndCheckClash.execute({
      familyId,
      eventName: ext.entity || "Wedding",
      eventDate: isoDate,
      startTime: ext.startTime || "19:00",
      endTime: ext.endTime || "23:00",
      venue: ext.venue || "TBD",
      expectedGuests: !isNaN(numVal) && ext.attribute === "guest_count" ? Math.round(numVal) : undefined,
    });
  } else if (ext.attribute === "guest_count" && !isNaN(numVal)) {
    const sql = isDelta
      ? `UPDATE events SET expected_guests = COALESCE(expected_guests, 0) + $1 WHERE family_id = $2 AND LOWER(name) LIKE LOWER($3);`
      : `UPDATE events SET expected_guests = $1 WHERE family_id = $2 AND LOWER(name) LIKE LOWER($3);`;
    const r = await pool.query(sql, [Math.round(numVal), familyId, `%${ext.entity}%`]);
    if (r.rowCount === 0) {
      await pool.query(
        `INSERT INTO events (family_id, name, expected_guests, status) VALUES ($1, 'Wedding', $2, 'confirmed');`,
        [familyId, Math.round(numVal)]
      );
    }
  } else {
    // Fuzzy-match existing vendor via fuse.js to avoid duplicate rows
    const allV = await pool.query(`SELECT id, name, quote_amount, paid_amt FROM vendors WHERE family_id = $1;`, [familyId]);
    let matchedVendor = null;
    if (allV.rows.length > 0) {
      const fuse = new Fuse(allV.rows, { keys: ["name"], threshold: 0.4 });
      const hits = fuse.search(ext.entity);
      if (hits.length > 0) matchedVendor = hits[0].item;
    }
    if (!matchedVendor) {
      const ins = await pool.query(
        `INSERT INTO vendors (family_id, name, category, status) VALUES ($1, $2, $3, 'unconfirmed') RETURNING id, name, quote_amount, paid_amt;`,
        [familyId, ext.entity, ext.entityType === "accommodation" ? "hotel" : "vendor"]
      );
      matchedVendor = ins.rows[0];
    }
    const v = matchedVendor;
    if (ext.attribute === "vendor_quote" && !isNaN(numVal)) {
      const unpaid = Math.max(0, numVal - Number(v.paid_amt || 0));
      const quoteKind = /plate/i.test(text) ? "per_plate" : /hour|hr/i.test(text) ? "per_hour" : /verbal/i.test(text) ? "verbal" : "total";
      const condText = ext.condition || text;
      const condMatch = condText.match(/(?:above|exceeds|>)\s*(\d+)[^\d]*(\d{3,5})/i);
      const hrMatch = condText.match(/(\d{3,5})\s*(?:per\s*extra\s*hour|extra\s*hr|extra\s*hour)/i);
      const conditionRules = {};
      if (condMatch) {
        conditionRules.threshold_pax = Number(condMatch[1]);
        conditionRules.base_rate = numVal;
        conditionRules.extra_rate = Number(condMatch[2]);
      }
      if (hrMatch) conditionRules.extra_hour_rate = Number(hrMatch[1]);

      await pool.query(
        `UPDATE vendors SET quote_amount = $1, quote_unit = $2, kind = $3, unpaid_amt = $4,
         description = COALESCE(NULLIF($5, ''), description),
         metadata = COALESCE(metadata, '{}'::jsonb) || jsonb_build_object('quote_condition', $5::text, 'condition_rules', $6::jsonb)
         WHERE id = $7;`,
        [numVal, quoteKind, quoteKind, unpaid, condText, JSON.stringify(conditionRules), v.id]
      );
    } else if (ext.attribute === "payment_amount" && !isNaN(numVal)) {
      const newPaid = Number(v.paid_amt || 0) + numVal;
      const quote = Number(v.quote_amount || 0);
      const unpaid = Math.max(0, quote - newPaid);
      const isAdv = /\b(adv|advance|booking)\b/i.test(text);
      const pStatus = !isConfirm ? "unconfirmed" : unpaid === 0 && quote > 0 ? "paid" : isAdv ? "advance_paid" : "partial";
      await pool.query(
        `UPDATE vendors SET paid_amt = $1, unpaid_amt = $2, payment_status = $3,
         metadata = COALESCE(metadata, '{}'::jsonb) || CASE WHEN $4 THEN jsonb_build_object('advance_amt', $5::text) ELSE '{}'::jsonb END
         WHERE id = $6;`,
        [newPaid, unpaid, pStatus, isAdv, String(numVal), v.id]
      );
      await pool.query(`INSERT INTO payments (family_id, vendor_id, paid_by, amount, method, status) VALUES ($1, $2, $3, $4, $5, $6);`, [
        familyId, v.id, sender, numVal, isAdv ? "advance" : "partial", isConfirm ? "confirmed" : "unconfirmed",
      ]);
    } else if (ext.attribute === "room_count" && !isNaN(numVal)) {
      await pool.query(`UPDATE vendors SET metadata = COALESCE(metadata, '{}'::jsonb) || jsonb_build_object('room_count', $1::text) WHERE id = $2;`, [Math.round(numVal), v.id]);
    }
    if (isConfirm) {
      await pool.query(`UPDATE vendors SET status = 'confirmed', payment_status = 'confirmed' WHERE id = $1;`, [v.id]);
      await pool.query(`UPDATE payments SET status = 'confirmed' WHERE family_id = $1 AND vendor_id = $2 AND status = 'unconfirmed';`, [familyId, v.id]);
      await pool.query(`UPDATE deadlines SET status = 'completed' WHERE family_id = $1 AND vendor_id = $2 AND status = 'pending';`, [familyId, v.id]);
      await pool.query(`UPDATE conflicts SET status = 'resolved' WHERE family_id = $1 AND status = 'open' AND description ILIKE $2;`, [familyId, `%${ext.entity}%`]);
    }
  }

  await pool.query(
    `INSERT INTO activity_ledger (family_id, actor, entity_type, action, payload) VALUES ($1, $2, $3, 'STATE_UPDATED', $4::jsonb);`,
    [familyId, sender, ext.entityType, JSON.stringify({ entity: ext.entity, attribute: ext.attribute, value: ext.value, rawText: text })]
  );
  console.log(`[SQL Updated] family=${familyId}, attr=${ext.attribute}, entity=${ext.entity}, val=${ext.value}`);
  return { status: "updated", entity: ext.entity, attribute: ext.attribute, value: ext.value };
}

function calcPaymentTotals(payments) {
  let confirmed = 0, unconfirmed = 0;
  for (const p of payments) {
    const amt = Number(p.amount) || 0;
    if (p.status === "confirmed") confirmed += amt;
    else unconfirmed += amt;
  }
  return { confirmedTotal: confirmed, unconfirmedTotal: unconfirmed };
}

async function runDomainExpert(familyId, text) {
  const lower = text.toLowerCase();
  if (/\b(history|past|audit|who changed|previous|ledger)\b/.test(lower)) {
    const led = await pool.query(
      `SELECT actor, entity_type, action, payload, created_at FROM activity_ledger WHERE family_id = $1 ORDER BY created_at DESC LIMIT 10;`,
      [familyId]
    );
    return { expert: "HistoryExpert", activityLedger: led.rows };
  }
  const { state } = await getWeddingState(familyId);
  if (/\b(pay|paid|payment|advance|upi|balance|pending|dues|kitna diya)\b/.test(lower)) {
    let totalQuotes = 0, totalPaid = 0, totalUnpaid = 0;
    const breakdown = Object.entries(state.vendors || {}).map(([name, v]) => {
      const paid = Number(v.paid_amt || 0);
      const qAmt = Number(v.quote_amount || 0);
      const unpaid = Number(v.unpaid_amt ?? Math.max(0, qAmt - paid));
      const payStatus = v.payment_status || "unconfirmed";
      totalQuotes += qAmt;
      totalPaid += paid;
      totalUnpaid += unpaid;
      return { vendor: name, vendor_status: v.status, quote: qAmt, kind: v.kind, paid_amt: paid, unpaid_amt: unpaid, payment_status: payStatus };
    });
    return {
      expert: "PaymentExpert",
      totals: { totalQuotes, totalPaid, totalUnpaid },
      breakdown,
      events: state.events,
      vendors: state.vendors,
    };
  }
  if (/\b(cater|catering|plate|bill|guest|pax|headcount|food|thali|kharcha)\b/.test(lower)) {
    const evList = Object.values(state.events || {});
    const caterer = Object.entries(state.vendors || {}).find(([, v]) => v.category === "caterer");
    let perPlate = Number(caterer?.[1]?.quote_amount || 0);
    const guests =
      state.events?.Wedding?.expected_guests ||
      evList.find((e) => e.expected_guests > 0)?.expected_guests ||
      0;
    // Evaluate conditional pricing via GoRules Zen Engine (with safe fallback)
    const rules = caterer?.[1]?.metadata?.condition_rules || {};
    let zenResult = { appliedRate: perPlate, grossBill: guests * perPlate, pendingBalance: Math.max(0, guests * perPlate - Number(caterer?.[1]?.paid_amt || 0)) };
    try {
      zenResult = await evaluatePricingRules.execute({
        guests,
        threshold_pax: Number(rules.threshold_pax || 0),
        base_rate: Number(rules.base_rate || perPlate),
        extra_rate: Number(rules.extra_rate || perPlate),
        overtimeHours: 0,
        extraHourRate: Number(rules.extra_hour_rate || 0),
        paidAmt: Number(caterer?.[1]?.paid_amt || 0),
      });
    } catch {}
    return {
      expert: "CateringHeadcountExpert (ZenEngine)",
      guestsUsed: guests,
      perPlateRate: zenResult.appliedRate,
      estimatedWeddingBill: zenResult.grossBill,
      pendingBalance: zenResult.pendingBalance,
      events: state.events,
      caterer: caterer?.[1] || null,
    };
  }
  return { expert: "WeddingStateExpert", state };
}

function filterSnapshotByEntity(snap, entity) {
  const key = (entity || "").toLowerCase();
  return {
    vendors: snap.vendors.filter((v) => v.name.toLowerCase().includes(key) || v.category.toLowerCase().includes(key)),
    payments: snap.payments.filter((p) => p.name.toLowerCase().includes(key)),
    conflicts: snap.conflicts.filter((c) => c.description.toLowerCase().includes(key)),
  };
}

async function crossValidateAndSend(userInput, draftReply, contextData, regenerateFn) {
  const valRaw = await callOllama(
    'You are a Cross-Validator. Check if Draft Reply accurately answers User Input based on Context Data, without assuming unconfirmed payments are paid or inventing numbers. Return ONLY JSON: {"valid":true|false,"reason":"string"}',
    `User Input: ${userInput}\nContext: ${JSON.stringify(contextData)}\nDraft Reply: ${draftReply}`,
    true,
    JSON_MODEL
  );
  try {
    const v = JSON.parse(valRaw);
    if (v.valid === false) {
      console.log(`[Cross-Validator] Re-evaluating: ${v.reason}`);
      return await regenerateFn(v.reason);
    }
  } catch {}
  return draftReply;
}

async function handleFamilyMessage(chatId, familyId, sender, text) {
  const history = recentChatHistory.get(chatId) || [];
  history.push(`${sender}: ${text}`);
  if (history.length > 5) history.shift();
  recentChatHistory.set(chatId, history);

  // Check if user is confirming pending HITL update(s)
  if (pendingUpdates.has(chatId) && /^(yes|haan|ha|ok|confirm|kar do|done)$/i.test(text.trim())) {
    const pendingList = pendingUpdates.get(chatId);
    pendingUpdates.delete(chatId);
    const results = [];
    for (const item of pendingList) {
      results.push(await dbUpdater(item.familyId, item.sender, item.text, item.ext));
    }
    const obs = await runObsCheckers.execute({ familyId: pendingList[0].familyId });
    return await callOllama(
      "You are The Speaker. Politely confirm that all approved updates have been saved to the database, and mention any new conflict only if one arises.",
      `Approved Updates: ${JSON.stringify(results)}\nObs Alerts: ${JSON.stringify(obs)}`
    );
  }

  const isObviousQuestion =
    /\?/.test(text) ||
    (/^(what|where|how|kitna|current)\b/i.test(text.trim()) && !/\b(is now|set|update|to \d+)\b/i.test(text));
  let route = "question";
  if (!isObviousQuestion) {
    const routeRaw = await callOllama(
      'Classify the message as "question" or "update". Return ONLY JSON: {"route":"question"|"update"}',
      text,
      true,
      JSON_MODEL
    );
    try {
      route = JSON.parse(routeRaw).route || "question";
    } catch {}
  }

  if (route === "question") {
    const expertData = await runDomainExpert(familyId, text);
    const isFullStatus = /\b(status|where do we stand|summary|all|sab|kya chal raha)\b/i.test(text);
    const sys = isFullStatus
      ? "You are The Speaker for an Indian wedding family tracker. ANTI-HALLUCINATION RULE: Use ONLY facts and numbers explicitly present in Expert Data. ALWAYS separate into two clear sections: 1) *Unconfirmed / Pending* (first) and 2) *Confirmed / Paid / Received* (second). NEVER mix them. Give a polite, clear WhatsApp message."
      : "You are The Speaker for an Indian wedding family tracker. ANTI-HALLUCINATION RULE: Use ONLY facts and numbers explicitly present in Expert Data. When an item has both confirmed/paid/received and unconfirmed amounts, ALWAYS show *Unconfirmed / Pending* first and *Confirmed / Paid / Received* separately. When asked for a total bill, state `estimatedWeddingBill` (guestsUsed × perPlateRate). Answer politely and concisely.";
    const usr = `Question from ${sender}: ${text}\nExpert Data:\n${JSON.stringify(expertData)}`;
    return await callOllama(sys, usr);
  }

  // Split multi-claim messages on newline or semicolon and extract ALL clauses
  const clauses = text.split(/[;\n]+/).map((s) => s.trim()).filter(Boolean);
  const pendingList = [];
  for (const clause of clauses) {
    const { ext } = await extractAndClassify(familyId, clause, history);
    pendingList.push({ familyId, sender, text: clause, ext });
  }
  pendingUpdates.set(chatId, pendingList);
  if (pendingList.length === 1) {
    const { ext } = pendingList[0];
    return `Should I update *${ext.entity}* (${ext.attribute}: *${ext.value}*)? Reply *"yes"* to confirm.`;
  }
  const summary = pendingList.map((p, i) => `${i + 1}. *${p.ext.entity}* (${p.ext.attribute}: *${p.ext.value}*)`).join("\n");
  return `Should I apply these ${pendingList.length} updates?\n${summary}\nReply *"yes"* to confirm.`;
}

async function startWhatsApp() {
  const { state, saveCreds } = await useMultiFileAuthState("auth_info_baileys");
  const { version } = await fetchLatestBaileysVersion();
  const sock = makeWASocket({ auth: state, version });

  sock.ev.on("creds.update", saveCreds);

  sock.ev.on("connection.update", ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      console.log("\nScan this QR code with WhatsApp -> Linked Devices:");
      qrcode.generate(qr, { small: true });
    }
    if (connection === "open") console.log(`WhatsApp connected (${GEMINI_API_KEY ? GEMINI_MODEL : SPEAKER_MODEL} + Neon DB)!`);
    if (connection === "close" && lastDisconnect?.error?.output?.statusCode !== DisconnectReason.loggedOut) {
      startWhatsApp();
    }
  });

  sock.ev.on("messages.upsert", async ({ messages }) => {
    for (const msg of messages) {
      if (!msg.message || msg.key.fromMe) continue;
      const text = msg.message.conversation || msg.message.extendedTextMessage?.text;
      if (!text) continue;
      const sender = msg.pushName || "Family Member";
      const chatId = msg.key.remoteJid;
      if (!chatId || !chatId.endsWith("@g.us")) continue; // Ignore DMs, groups only

      if (text.toLowerCase().startsWith("/activate")) {
        activeGroups.add(chatId);
        const arg = text.slice(9).trim();
        if (arg.toLowerCase() === "srivastava") {
          chatFamilyMap.set(chatId, DEFAULT_FAMILY_ID);
          await sock.sendMessage(chatId, { text: `Activated Srivastava Family demo thread (\`${DEFAULT_FAMILY_ID}\`) for this group!` }, { quoted: msg });
        } else if (arg) {
          const existing = await pool.query(`SELECT id, name FROM families WHERE LOWER(name) = LOWER($1) LIMIT 1;`, [arg]);
          if (existing.rows.length > 0) {
            chatFamilyMap.set(chatId, existing.rows[0].id);
            await sock.sendMessage(chatId, { text: `Re-linked existing wedding thread: *${existing.rows[0].name}*\nThread ID: \`${existing.rows[0].id}\`` }, { quoted: msg });
          } else {
            const newId = await createNewWeddingThread(chatId, arg);
            await sock.sendMessage(chatId, { text: `Activated new wedding thread: *${arg}*\nThread ID: \`${newId}\`` }, { quoted: msg });
          }
        } else if (!chatFamilyMap.has(chatId)) {
          const weddingName = `${sender}'s Wedding`;
          const newId = await createNewWeddingThread(chatId, weddingName);
          await sock.sendMessage(chatId, { text: `Activated new wedding thread: *${weddingName}*\nThread ID: \`${newId}\`` }, { quoted: msg });
        } else {
          await sock.sendMessage(chatId, { text: `Already active on thread: \`${chatFamilyMap.get(chatId)}\`` }, { quoted: msg });
        }
        continue;
      }
      if (text.toLowerCase().startsWith("/new")) {
        activeGroups.add(chatId);
        const weddingName = text.slice(4).trim() || `${sender}'s Wedding`;
        const newId = await createNewWeddingThread(chatId, weddingName);
        await sock.sendMessage(chatId, { text: `Created new wedding thread: *${weddingName}*\nThread ID: \`${newId}\`` }, { quoted: msg });
        continue;
      }
      if (!activeGroups.has(chatId)) continue; // Ignore other groups

      console.log(`[WhatsApp] ${sender}: ${text}`);
      try {
        await sock.sendPresenceUpdate("composing", chatId);
        const familyId = chatFamilyMap.get(chatId) || DEFAULT_FAMILY_ID;
        const reply = await handleFamilyMessage(chatId, familyId, sender, text);
        await sock.sendMessage(chatId, { text: reply }, { quoted: msg });
      } catch (err) {
        console.error("Error:", err.message);
      } finally {
        await sock.sendPresenceUpdate("paused", chatId).catch(() => {});
      }
    }
  });
}

startWhatsApp();
