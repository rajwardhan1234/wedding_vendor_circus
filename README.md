# Problem 40: The Wedding Vendor Circus (`eve` Agent)

An **`eve.dev`** (TypeScript + Markdown) agent backed by **PostgreSQL** (lean 7-table schema), **Google Gemini (`gemini-3.5-flash-lite`)**, **Ollama (`qllama/bge-small-en-v1.5`)**, **GoRules Zen Engine**, and a **WhatsApp Group Bridge (`@whiskeysockets/baileys`)** that keeps an Indian family's wedding vendors, quotes, advances, and dates straight—so nothing is paid twice or forgotten.

## What It Does
- **WhatsApp Group Bridge (`whatsapp-bridge.mjs`):** Supports multiple parallel wedding threads (`/new <Wedding Name>`, `/activate <Wedding Name>`), live `"typing..."` indicator, and HITL `"yes"` confirmation before saving updates.
- **Semantic + Structured Extraction (`semantic-layer.mjs` + `zod`):** Uses `qllama/bge-small-en-v1.5` embeddings, Indian number normalization (`25k`, `1.5 lakh`), `fuse.js` fuzzy vendor matching, `chrono-node` date parsing, and `zod` schema validation.
- **Deterministic Pricing & Risk (`tools/evaluatePricingRules.ts`, `rules/pricing-rules.json`):** Uses **GoRules Zen Engine** for conditional per-plate thresholds, overtime, and pending balance math.
- **Lean 7-Table PostgreSQL (`schema.sql`):** `families`, `events`, `vendors` (with `kind`, `quote_amount`, `paid_amt`, `unpaid_amt`, `payment_status`), `payments`, `deadlines`, `conflicts`, and `activity_ledger` (immutable audit history, queried only when history is asked).
- **Event Conflict & Suggestion Tools (`tools/*.ts`):** `upsertEventAndCheckClash.ts` (auto timing-overlap detection), `runObsCheckers.ts`, `suggestConflictResolutions.ts` (on-demand), `getStatusSnapshot.ts`, and `executeApprovedAction.ts`.

## `eve` Features Used & Why
- **Instructions (`instructions.md`):** Enforces the 3-stage claim pipeline, Hinglish tone, non-accusatory conflict framing, and HITL safety.
- **Tools (`tools/*.ts`):** Focused TypeScript tools with `zod` schemas connected to PostgreSQL and GoRules Zen Engine.
- **Schedules (`schedules/daily-digest.md`):** Automated morning digest & hold-expiry nudges.

## Environment Variables (Names Only)
- `DATABASE_URL`
- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- `OLLAMA_EMBED_URL`
- `EMBED_MODEL`

## How to Run
1. Install dependencies: `npm install`
2. Apply `schema.sql` to your PostgreSQL database.
3. Pull the embedding model: `ollama pull qllama/bge-small-en-v1.5`
4. Start the WhatsApp Bridge: `node whatsapp-bridge.mjs` (scan QR, then send `/new <Wedding Name>` or `/activate <Wedding Name>` in your group).

## Example Conversations
1. **Rajeev:** *"Where do we stand?"*
   **Agent:** Separates **Unconfirmed / Pending** items first and **Confirmed / Paid / Received** items second, flagging any double-payment alerts or expiring holds.
2. **Brother:** *"Royal Decorators ko ₹50,000 advance diya"*
   **Agent:** Asks `"Should I update *Royal Decorators* (payment_amount: *50000*)? Reply 'yes' to confirm."` $\rightarrow$ on `yes`, logs to `payments`, updates `vendors.paid_amt` & `unpaid_amt`, and appends to `activity_ledger`.
