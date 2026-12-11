# Problem 40: The Wedding Vendor Circus

An **eve** agent that keeps an Indian family's wedding vendors, quotes, advances, and dates straight—so nothing is paid twice or forgotten.

## What It Does
- **Intake & Routing (`intake.py`):** Classifies incoming Hinglish/English messages as a **Question** (fast-path to `The Speaker`) or an **Update** (`Legislature` $\rightarrow$ `Obs` $\rightarrow$ `The Speaker`).
- **Claim & Evidence + Immutable Ledger (`legislature.py`, `schema.sql`):** Records *who* said *what* with `idempotency_key` deduplication and appends every quote/payment/priority change to `activity_ledger`.
- **Deterministic Risk Engine (`obs.py`):** Pure-code/SQL checkers for **double payments**, **headcount mismatches**, **schedule clashes**, and **expiring deadlines/unwritten quotes**.
- **Hybrid Judgement & HITL (`judiciary.py`, `hitl.py`, `executor.py`):** Evaluates conflicts with `qwen3:1.7b`, frames polite non-accusatory questions, and **blocks** any payment confirmation or vendor message until a family member approves.
- **Unified Status (`speaker.py`):** Answers *"Where do we stand?"* in seconds.
- **Proactive Digest (`scheduler.py`) & Channel Slot (`channel.py`):** Morning digest trigger and WhatsApp/Telegram webhook adapter.

## `eve` Features Used & Why
- **Tools:** `Legislature` tool-calling (`record_claim_and_ledger`, `upsert_vendor_quote`, `set_vendor_priority`, `create_deadline`) and `Obs` deterministic SQL checkers.
- **Human-in-the-Loop (HITL):** Mandatory approval gate (`hitl.py` + `approvals` table) before `Executor` logs confirmed payments or sends Hinglish vendor messages.
- **Schedules:** `scheduler.py` for daily morning digests and expiring hold nudges.
- **Subagents / Modular Roles:** Separate `Legislature`, `Obs`, `Judiciary`, `Executor`, and `The Speaker` modules.
- **Observability & Evals:** `observability.py` (`@trace_step` JSON logs) and `evals.py` (deterministic conflict & idempotency tests).

## Environment Variables (Names Only)
- `DATABASE_URL`
- `OLLAMA_URL`
- `OLLAMA_MODEL`

## How to Run
1. Install dependencies: `pip install psycopg2-binary requests`
2. Start Ollama with `qwen3:1.7b`: `ollama pull qwen3:1.7b`
3. Apply `schema.sql` and `seed.sql` to your PostgreSQL database.
4. Run evals: `python evals.py`
5. Test status summary: `python -c "from speaker import speak_status; print(speak_status('11111111-1111-1111-1111-111111111111'))"`

## Example Conversations
1. **Rajeev:** *"Where do we stand?"*
   **Agent:** Summarizes confirmed vs. pending vendors, flags the ₹25,000 Gulmohar Decor double-payment alert, Shutterbug Studio's overdue sangeet reply, and Hotel Kesar Inn's expiring room hold.
2. **Rajeev:** *"Annapurna Caterers revised quote to 1250 per plate for 420 guests"*
   **Agent:** Records the claim, updates `vendor_quotes`, appends `QUOTE_REVISED` to `activity_ledger`, re-runs `Obs`, and summarizes the updated status.
