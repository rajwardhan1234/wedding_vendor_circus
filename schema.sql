-- Wedding Vendor Circus - PostgreSQL Schema (12 Tables)
-- Includes JSONB for flexible vendor terms/payloads and idempotency_key for deduplication.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Families
CREATE TABLE IF NOT EXISTS families (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    city TEXT,
    wedding_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Family Members
CREATE TABLE IF NOT EXISTS family_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT, -- e.g. 'father', 'mother', 'bride', 'uncle'
    phone TEXT,
    channel_user_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Events
CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    name TEXT NOT NULL, -- haldi, mehendi, sangeet, wedding, reception
    event_date DATE,
    start_time TIME,
    end_time TIME,
    venue TEXT,
    expected_guests INT,
    notes JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Vendors
CREATE TABLE IF NOT EXISTS vendors (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL, -- caterer, decorator, tent, photographer, mehendi, dj, band, pandit, florist, lights, transport, hotel
    phone TEXT,
    status TEXT NOT NULL DEFAULT 'unconfirmed', -- unconfirmed, confirmed, pending_reply, at_risk
    priority TEXT NOT NULL DEFAULT 'medium', -- high, medium, low
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Vendor Quotes
CREATE TABLE IF NOT EXISTS vendor_quotes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    vendor_id UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    event_id UUID REFERENCES events(id) ON DELETE SET NULL,
    amount NUMERIC(12, 2),
    rate_type TEXT, -- flat, per_plate, per_hand, per_hour, verbal
    quoted_pax INT,
    terms JSONB DEFAULT '{}'::jsonb, -- flexible extra terms (e.g. overtime rate, sound permission)
    is_written BOOLEAN NOT NULL DEFAULT FALSE,
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Payments
CREATE TABLE IF NOT EXISTS payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    vendor_id UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    paid_by_member_id UUID REFERENCES family_members(id) ON DELETE SET NULL,
    amount NUMERIC(12, 2) NOT NULL,
    payment_method TEXT, -- UPI, cash, bank_transfer
    payment_type TEXT DEFAULT 'advance', -- advance, balance, full
    status TEXT NOT NULL DEFAULT 'unconfirmed', -- unconfirmed, confirmed, disputed
    paid_at TIMESTAMPTZ,
    details JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Evidence
CREATE TABLE IF NOT EXISTS evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL, -- whatsapp_text, voice_note, screenshot, manual
    raw_content TEXT,
    media_url TEXT,
    sender_name TEXT,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

-- 8. Claims
CREATE TABLE IF NOT EXISTS claims (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    evidence_id UUID REFERENCES evidence(id) ON DELETE SET NULL,
    claimed_by_member_id UUID REFERENCES family_members(id) ON DELETE SET NULL,
    vendor_id UUID REFERENCES vendors(id) ON DELETE SET NULL,
    claim_type TEXT NOT NULL, -- quote, payment, schedule, headcount, deadline, status
    extracted_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence NUMERIC(3, 2) DEFAULT 0.80,
    status TEXT NOT NULL DEFAULT 'unverified', -- unverified, verified, disputed, rejected
    idempotency_key TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Activity Ledger (Immutable Event History)
CREATE TABLE IF NOT EXISTS activity_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    actor TEXT NOT NULL, -- family_member name, 'legislature', 'executor', 'hitl'
    entity_type TEXT NOT NULL, -- vendor, quote, payment, deadline, conflict
    entity_id UUID,
    action TEXT NOT NULL, -- CLAIM_RECORDED, QUOTE_REVISED, PAYMENT_CLAIMED, PAYMENT_VERIFIED, PRIORITY_UPDATED, etc.
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. Conflicts
CREATE TABLE IF NOT EXISTS conflicts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    conflict_type TEXT NOT NULL, -- double_payment, headcount_mismatch, schedule_clash, missing_quote, deadline_risk
    severity TEXT NOT NULL DEFAULT 'medium', -- high, medium, low
    description TEXT NOT NULL,
    related_entities JSONB DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'open', -- open, resolved, dismissed
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 11. Approvals (HITL Gate)
CREATE TABLE IF NOT EXISTS approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    conflict_id UUID REFERENCES conflicts(id) ON DELETE SET NULL,
    action_type TEXT NOT NULL, -- confirm_payment, send_vendor_message, resolve_conflict
    proposed_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending', -- pending, approved, rejected
    decided_by_member_id UUID REFERENCES family_members(id) ON DELETE SET NULL,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. Deadlines
CREATE TABLE IF NOT EXISTS deadlines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    vendor_id UUID REFERENCES vendors(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    due_at TIMESTAMPTZ NOT NULL,
    priority TEXT NOT NULL DEFAULT 'high', -- high, medium, low
    status TEXT NOT NULL DEFAULT 'pending', -- pending, completed, missed
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Helpful Indexes
CREATE INDEX IF NOT EXISTS idx_claims_family_status ON claims(family_id, status);
CREATE INDEX IF NOT EXISTS idx_ledger_family_entity ON activity_ledger(family_id, entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_conflicts_family_status ON conflicts(family_id, status);
CREATE INDEX IF NOT EXISTS idx_deadlines_family_due ON deadlines(family_id, due_at);
