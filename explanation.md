# Architecture Explanation — Problem 40: The Wedding Vendor Circus

This document explains the **design decisions, trade-offs, and `eve.dev` module responsibilities**.

---

## 1. Core Design Principles

1. **3-Model Mixture Pipeline (`bge-small-en-v1.5` + `qwen3:1.7b` + `gemma3:4b`):**
   * **`qllama/bge-small-en-v1.5` (`semantic-layer.mjs`):** Resolves Hinglish synonyms (`pax`/`plates`/`ladies`/`aadmi` $\rightarrow$ `guest_count`, `₹`/UPI/advance $\rightarrow$ `payment_amount`) with a deterministic currency-vs-headcount guard.
   * **`qwen3:1.7b`:** Handles **Router**, **Strict JSON Extraction**, and **Cross-Validation** (for payment/quote updates).
   * **`gemma3:4b`:** Handles **The Speaker** (natural, WhatsApp-ready replies).
   * All inter-model handoffs use **strict JSON**.
2. **3-Stage Claim Pipeline (`Contextual Extraction -> Claim Validation -> Claim & Evidence`):**
   * Raw Hinglish WhatsApp messages are extracted into `entity`, `entityType`, `attribute`, `value`, `unit`, `source`, `claimTime`, and `condition`.
   * `recordClaimAndLedger.ts` deterministically validates entity-attribute compatibility and missing context, preserving valid claims as `unverified` and flagging incompatible ones as `ambiguous`—with `idempotency_key` deduplication.
2. **Never Erase History (`Activity Ledger`):**
   * `activity_ledger` is an append-only event log (`CLAIM_VALIDATED`, `QUOTE_REVISED`, `EXECUTED_*`). `vendor_quotes` and `payments` represent the derived current state.
3. **Proactive vs. On-Demand Conflict Handling:**
   * **Event-Based Conflict Manager (`upsertEventAndCheckClash.ts`):** Runs automatically whenever an event is added or its timing changes, surfacing overlaps immediately.
   * **Deterministic Obs (`runObsCheckers.ts`):** Pure SQL checks for double payments and expiring deadlines.
   * **Suggestion Manager (`suggestConflictResolutions.ts`):** Runs *only when explicitly asked* by the family to propose logical resolution options.
4. **Human-in-the-Loop (`executeApprovedAction.ts`):**
   * Money decisions and vendor messages belong strictly to the family—nothing is executed without approval.

---

## 2. `eve.dev` Project Structure

| File | Role |
| :--- | :--- |
| `instructions.md` | System rules, 3-stage claim pipeline, routing, and HITL/tone guardrails |
| `tools/recordClaimAndLedger.ts` | Claim validation, `idempotency_key` deduplication, and `activity_ledger` logging |
| `tools/upsertVendorQuote.ts` | Stores revised vendor quotes and logs `QUOTE_REVISED` |
| `tools/upsertEventAndCheckClash.ts` | Event-Based Conflict Manager (immediate timing-overlap detection) |
| `tools/runObsCheckers.ts` | Deterministic SQL checkers for double payments and urgent deadlines |
| `tools/suggestConflictResolutions.ts` | On-demand Suggestion Manager for open conflicts |
| `tools/getStatusSnapshot.ts` | Fast-path *"Where do we stand?"* DB snapshot |
| `tools/executeApprovedAction.ts` | Executes family-approved actions and logs to `activity_ledger` |
| `schedules/daily-digest.md` | Morning digest cron (`0 8 * * *`) |
| `schema.sql` & `seed.sql` | 12-table PostgreSQL schema (`JSONB` + `idempotency_key`) and Problem 40 seed data |
