# Database Schema (`db/`)

Plain PostgreSQL (Neon) schema for the wedding-management chat assistant.

## Tables & Views

- `wedding` — Root record for the single wedding (name, date, venue, city).
- `members` — Real people who chat with the bot, with roles and approval permissions.
- `messages` — Append-only log of every user and bot chat message.
- `chat_state` — Bot memory per chat thread (acting member and at most one pending approval or question).
- `events` — Wedding events (Haldi, Sangeet, Wedding, etc.) with dates, times, venue, and guest range.
- `vendors` — Wedding vendors with quotes, guest capacity, budget, booking status, and `curfew_time`.
- `event_vendors` — Junction table mapping which vendor serves which event.
- `payments` — Individual reported payments to vendors, enforced to belong to the same wedding.
- `ledger` — Append-only audit trail of approved changes.
- `vendor_balances` (view) — Computed `confirmed_paid`, `unverified_paid`, and `remaining` (for `total` quotes) per vendor.

## Files

- `schema.sql` — All tables, indexes, constraints, append-only triggers, and `vendor_balances` view.
- `seed.sql` — Demo data for the Srivastava Wedding.
- `verify.sql` — Constraint and view verification checks (`PASS` / `FAIL`).
