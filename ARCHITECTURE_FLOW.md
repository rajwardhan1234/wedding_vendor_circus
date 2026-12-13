# Wedding Vendor Circus — Architecture & Model Flow

## Models Used
* **Semantic Synonym Layer:** `qllama/bge-small-en-v1.5` (Ollama embeddings + deterministic currency/headcount guard)
* **Router, JSON Extractor & Cross-Validator:** `qwen3:4b-instruct` (non-thinking, strict JSON)
* **The Speaker (WhatsApp Reply):** `gemma3:4b` (warm, natural English/Hinglish)
* **Domain Experts & Risk Engine:** Pure SQL + JavaScript (zero LLM math)
* **Database:** Neon PostgreSQL (12 tables, `JSONB`, `idempotency_key`)
* **Channel:** WhatsApp Group Bridge (`whatsapp-bridge.mjs` via Baileys, `/activate`, `/new`)

---

## End-to-End Flow

```text
WhatsApp Group (/activate or /new <Wedding Name>)
  │
  ▼
[WhatsApp Bridge] (whatsapp-bridge.mjs)
  │
  ▼
[Router] (Deterministic Question Guard + qwen3:4b-instruct)
  │
  ├──► QUESTION PATH:
  │      │
  │      ▼
  │    [Domain Experts - Pure SQL/JS]
  │      ├── PaymentExpert (confirmed vs unconfirmed totals)
  │      ├── CateringHeadcountExpert (guests × per-plate math)
  │      ├── ScheduleExpert (event timings & clashes)
  │      ├── DeadlineQuoteExpert (expiring holds & missing quotes)
  │      └── StatusOverviewExpert ("Where do we stand?")
  │      │
  │      ▼
  │    [The Speaker] (gemma3:4b) ──► WhatsApp Group Reply
  │
  └──► UPDATE PATH:
         │
         ▼
       [Semantic Layer] (qllama/bge-small-en-v1.5 + currency/headcount guard)
         │
         ▼
       [JSON Extractor] (qwen3:4b-instruct -> entity, value, unit, condition)
         │
         ▼
       [DB Updater & Claim Validation] (recordClaimAndLedger.ts + delta/set SQL)
         ├── claims & activity_ledger (immutable, idempotency_key)
         └── events / payments (unconfirmed) / vendor_quotes
         │
         ▼
       [Obs + Event Conflict Manager] (runObsCheckers.ts / upsertEventAndCheckClash.ts)
         │
         ▼
       [The Speaker] (gemma3:4b) ──► WhatsApp Group Reply
```
