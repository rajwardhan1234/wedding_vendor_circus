# Problem 40: The Wedding Vendor Circus (`eve` Agent)

An **`eve.dev`** (TypeScript + Markdown) agent backed by **PostgreSQL** and **Ollama (`qwen3:1.7b` / `qwen3:4b`)** that keeps an Indian family's wedding vendors, quotes, advances, and dates straight—so nothing is paid twice or forgotten.

## What It Does
- **3-Stage Claim Pipeline (`tools/recordClaimAndLedger.ts`):** Contextual Extraction (`entity`, `attribute`, `value`, `unit`, `source`, `claimTime`, `condition`) $\rightarrow$ deterministic Claim Validation $\rightarrow$ `claims` + immutable `activity_ledger` with `idempotency_key` deduplication.
- **Event-Based Conflict Manager (`tools/upsertEventAndCheckClash.ts`):** Automatically detects and surfaces overlapping event timings the moment an event is added or updated.
- **Deterministic Risk Engine (`tools/runObsCheckers.ts`):** Pure-SQL checkers for double payments and expiring deadlines.
- **On-Demand Suggestion Manager (`tools/suggestConflictResolutions.ts`):** Runs *only when asked* to propose practical resolution options for open conflicts.
- **Human-in-the-Loop (`tools/executeApprovedAction.ts`):** Requires explicit family approval before confirming payments or sending vendor messages.
- **Unified Status (`tools/getStatusSnapshot.ts`):** Answers *"Where do we stand?"* in seconds.
- **Proactive Schedule (`schedules/daily-digest.md`):** Daily 8:00 AM digest of expiring holds and urgent clashes.

## `eve` Features Used & Why
- **Instructions (`instructions.md`):** Enforces the 3-stage claim pipeline, Hinglish tone, non-accusatory conflict framing, and HITL safety.
- **Tools (`tools/*.ts`):** 7 focused TypeScript tools with `zod` schemas connected to PostgreSQL.
- **Schedules (`schedules/daily-digest.md`):** Automated morning digest & hold-expiry nudges.

## Environment Variables (Names Only)
- `DATABASE_URL`
- `OLLAMA_URL`
- `OLLAMA_MODEL`

## How to Run
1. Install dependencies: `npm install`
2. Apply `schema.sql` and `seed.sql` to your PostgreSQL database.
3. Verify `eve` discovery: `npx eve info`
4. Start the `eve` dev server: `npm run dev`

## Example Conversations
1. **Rajeev:** *"Where do we stand?"*
   **Agent:** Calls `getStatusSnapshot` and summarizes confirmed vs. pending vendors, the ₹25,000 Gulmohar Decor double-payment alert, Shutterbug Studio's overdue sangeet reply, and Hotel Kesar Inn's expiring room hold.
2. **Brother:** *"Maine Royal Decorators ko ₹15,000 UPI kar diye."* (followed by forwarding the same receipt)
   **Agent:** Calls `recordClaimAndLedger`—stores the first claim as `unverified`, deduplicates the second via `idempotency_key`, and never marks the payment confirmed without proof.
