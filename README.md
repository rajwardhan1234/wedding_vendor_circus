# Wedding Planning Chat Assistant

A deterministic-first, Neon PostgreSQL-backed wedding management assistant where **code** owns all state, math, validation, and database writes, while **LLMs** only classify/extract commands (`Brain`) and phrase verified query results (`Mouth`).

See [architecture.html](architecture.html) for the visual system diagram.

## Stack & Models
- **Database**: PostgreSQL on **Neon** (`db/schema.sql`)
- **Brain (LLM)**: `gemini-3.5-flash-lite` via Google AI Studio API (`BRAIN_*` in `.env`)
- **Mouth (LLM)**: `openai/gpt-oss-20b` via Groq API (`MOUTH_*` in `.env`)
- **Orchestrator & Endpoint**: `src/pipeline.py` (`handle_message`) exposed via Vercel Python serverless route `api/chat.py` (`/api/chat`)

## Use Case
Tracks **one family wedding** (events, vendors, event–vendor links, payments, and an append-only audit ledger) through a multi-member family chat:
- Family members (e.g., an admin with `can_approve = true` and members with `can_approve = false`) report events, vendor quotes, and payments in natural language.
- Every change is checked for conflicts/diffs and **confirmed by an approver** before committing to PostgreSQL.
- Payments start **`unverified`** unless a UPI/transaction `reference` is provided and approved (or later confirmed via `confirm_payment`), keeping `vendor_balances.confirmed_paid` accurate.

## End-to-End Flow (`src/pipeline.py`)
1. **Session & Memory** (`src/memory.py`): Loads the acting `member` from `members` (never from message text), logs the incoming `user` message to append-only `messages`, and reads `chat_state.pending` (zero in-RAM state).
2. **Gate** (`src/gate.py`): Normalizes text (lowercase, punctuation stripped) and resolves:
   - Pending `approval`: `"yes"`, `"haan"`, `"yes please"`, `"kar do"`, `"theek hai"`, `"no"`, `"nahi"`, `"cancel"`, etc. Multi-clause replies (e.g., `"yes but change the date"`) pass through to Brain.
   - Pending `question` (`pick_option` / `missing_field`): matches numbered options, exact text, or unique digit overlap (e.g., `"14th is correct"` → `"Feb 14"`), reprompting `"Please reply 1 or 2."` if ambiguous or if `YES_WORDS` are sent for `missing_field`. New questions or `UPDATE_STARTS` sentences pass through to Brain.
   - Bare `yes`/`no` with nothing pending → `"There's nothing waiting for approval."`.
   - On `"yes"`, commits all pending proposals in **one transaction** + `ledger` rows and clears `pending`.
3. **Brain** (`src/brain.py`): Classifies into `UPDATE`, `QUERY`, or `CHAT` (`small_talk`: `greeting`/`thanks` only) with `SENDER` and `KNOWN EVENTS/VENDORS/MEMBERS` context, extracts `"commands": [...]` with typed args, and retries transient `429`/`503`/`TimeoutError` responses.
4. **UPDATE path**:
   - **Hand** (`src/hand.py`): Validates & cleans args (`clean_args()`, `parse_date_text()`), resolves `paid_by` from `paid_by_name` or `sender_member_id` (raising `NeedsInput` if unknown), resolves same-batch `create_vendor`/`create_event` dependencies, computes field-level `changes` diffs (`old → new`) against existing rows, supports `merge_events` and `confirm_payment`, and stores `curfew_time`.
   - **FL** (`src/fl.py`): Checks `changed_value`, `needs_review`, `duplicate_reference`, `duplicate_payment`, `budget_overrun`, `curfew_conflict` (on vendor create/update, link, and event `end_time` updates), linked-only `capacity_shortfall` (or `capacity_unchecked` when unlinked), and shared-venue/vendor `event_clash` (`event_overlap_info` otherwise, treating `end_time <= start_time` as next-day).
   - **Ask Family**: Code-templated approval prompt (`format_approval_question()`) showing diffs + FL findings + `"Reply yes or no."` saved in `chat_state`.
5. **QUERY path**:
   - **Eye** (`src/eye.py`): Named read-only SQL queries (`vendor_balance`, `event_schedule`, `vendor_list`, `payment_history`, `wedding_summary`).
   - **FL** (`src/fl.py`): Surfaces query-relevant conflicts (`unverified_payment`, `disputed_payment`, `overpaid`, `capacity_shortfall`, `verbal_quote`, `hold_expiring`).
   - **Mouth** (`src/mouth.py`): Phrases Eye's numbers + FL's conflicts in natural language with **no new numbers**.
6. **Error Safety**: Uses a PostgreSQL `SAVEPOINT` per turn; on any exception, rolls back cleanly, logs, and replies `"I couldn't process that, nothing was saved"`.

## Project Structure
- `app.py` — Streamlit chat UI (`streamlit run app.py`)
- `api/` — `chat.py` (Vercel `/api/chat` HTTP handler), `vercel.json`, `requirements.txt`
- `db/` — `schema.sql`, `seed.sql`, `verify.sql`, `README.md`
- `src/` — `db.py`, `memory.py`, `gate.py`, `brain.py`, `hand.py`, `fl.py`, `eye.py`, `mouth.py`, `pipeline.py`
- `tests/` — 9 unit test suites (`42` tests), 5 Neon integration test suites, `test_pipeline_flows.py` (8 end-to-end flow tests), `extraction_cases.json`, and `sample_conversations.json`

## Running Tests
```powershell
# Unit tests (no DB or network)
python -m unittest tests/test_gate.py tests/test_memory.py tests/test_brain.py tests/test_fl.py tests/test_hand.py tests/test_eye.py tests/test_mouth.py tests/test_pipeline.py tests/test_api_chat.py -v

# Integration & flow tests against Neon (truncates all tables back to 0 rows after each test)
python -m unittest tests/test_part1_integration.py tests/test_part2_integration.py tests/test_part3_integration.py tests/test_part4_integration.py tests/test_part5_integration.py tests/test_pipeline_flows.py -v
```
