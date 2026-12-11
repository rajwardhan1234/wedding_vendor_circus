# Architecture Explanation — Problem 40: The Wedding Vendor Circus

This document explains the **design decisions, trade-offs, and module responsibilities** behind the system.

---

## 1. Core Design Principles

1. **A Conversation Is Evidence, Not Truth (`Claim & Evidence Layer`)**
   * Multiple family members (Rajeev, Anju, Brother, Neha) message vendors in parallel.
   * Instead of letting one WhatsApp message silently overwrite another, `Legislature` records every extracted fact as a `claim` with `idempotency_key` deduplication, `confidence`, and `status` (`unverified` | `verified` | `disputed`).
2. **Never Erase History (`Activity Ledger`)**
   * Vendor quotes change multiple times (e.g., ₹50k $\rightarrow$ ₹60k $\rightarrow$ ₹55k).
   * `activity_ledger` is an append-only event log (`CLAIM_RECORDED`, `QUOTE_REVISED`, `PRIORITY_UPDATED`, `DEADLINE_CREATED`, `EXECUTED_*`). `vendor_quotes` and `payments` represent the derived current state.
3. **LLM for Understanding, Deterministic Code for Math & Rules (`Obs` vs. `Judiciary`)**
   * `qwen3:1.7b` handles messy Hinglish parsing (`intake.py`, `legislature.py`), judgement (`judiciary.py`), and natural summaries (`speaker.py`).
   * `obs.py` uses **zero LLM calls**—pure SQL and Python—to catch double payments, headcount mismatches, schedule clashes, and expiring holds with 100% repeatability.
4. **Money & Vendor Decisions Belong to the Family (`HITL` + `Executor`)**
   * `executor.py` enforces a hard check: if an approval row's status is not `'approved'`, execution is **blocked**.

---

## 2. Module-by-Module Breakdown

| Module | Role | Uses LLM? | Key Tables |
| :--- | :--- | :--- | :--- |
| `channels.py` | Plug-in slot for WhatsApp / Telegram webhooks | No | — |
| `intake.py` | Classifies `question` (fast path) vs. `update` | Yes (`qwen3:1.7b`) | — |
| `legislature.py` | Priority + Info Manager; records claims, quotes, deadlines | Yes (`qwen3:1.7b` tools) | `claims`, `activity_ledger`, `vendor_quotes`, `vendors`, `deadlines` |
| `obs.py` | 4 deterministic checkers (Payment, Headcount, Schedule, Deadline) | No (Pure SQL/Python) | `conflicts`, `payments`, `vendor_quotes`, `events`, `deadlines` |
| `judiciary.py` | Evaluates open conflicts, decides `needs_hitl`, frames polite questions | Yes (`qwen3:1.7b` JSON) | `conflicts` |
| `hitl.py` | Creates pending approval requests & records family decisions | No | `approvals` |
| `executor.py` | Executes approved actions & logs to `activity_ledger` | No | `approvals`, `conflicts`, `activity_ledger` |
| `speaker.py` | Generates *"Where do we stand?"* summary from DB snapshot | Yes (`qwen3:1.7b`) | `vendors`, `payments`, `conflicts`, `deadlines` |
| `scheduler.py` | Proactive daily digest & hold-expiry trigger | Orchestrator | All via `Obs` $\rightarrow$ `Speaker` |
| `observability.py` | `@trace_step` decorator logging JSON latency & status | No | — |
| `evals.py` | Verifies deterministic conflict detection & idempotency | No | `claims`, `conflicts`, `payments` |
