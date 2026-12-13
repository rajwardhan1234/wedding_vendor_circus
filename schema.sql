-- Wedding Vendor Circus - Lean 7-Table PostgreSQL Schema
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Families (1 row per wedding thread)
CREATE TABLE IF NOT EXISTS families (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    city TEXT,
    wedding_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Events
CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    event_date DATE,
    start_time TIME,
    end_time TIME,
    venue TEXT,
    expected_guests INT DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'confirmed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Vendors (combines vendor + quote + payment summary in 1 row)
CREATE TABLE IF NOT EXISTS vendors (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'vendor',
    description TEXT,
    status TEXT NOT NULL DEFAULT 'unconfirmed', -- confirmed, unconfirmed, pending_reply
    quote_amount NUMERIC(12, 2) DEFAULT 0,
    quote_unit TEXT DEFAULT 'flat', -- flat, per_plate, verbal
    kind TEXT DEFAULT 'total', -- per_plate, total, per_hour, verbal
    is_written BOOLEAN NOT NULL DEFAULT FALSE,
    paid_amt NUMERIC(12, 2) DEFAULT 0,
    unpaid_amt NUMERIC(12, 2) DEFAULT 0,
    payment_status TEXT NOT NULL DEFAULT 'unconfirmed', -- confirmed, unconfirmed
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Payments (individual UPI / advance transactions)
CREATE TABLE IF NOT EXISTS payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    vendor_id UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    paid_by TEXT,
    amount NUMERIC(12, 2) NOT NULL,
    method TEXT DEFAULT 'UPI',
    status TEXT NOT NULL DEFAULT 'unconfirmed', -- confirmed, unconfirmed, disputed
    paid_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Deadlines
CREATE TABLE IF NOT EXISTS deadlines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    vendor_id UUID REFERENCES vendors(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    due_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- pending, completed
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Conflicts
CREATE TABLE IF NOT EXISTS conflicts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    conflict_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium',
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open', -- open, resolved
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Activity Ledger (immutable history - read only when asked)
CREATE TABLE IF NOT EXISTS activity_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    actor TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    action TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
