-- Wedding-management chat assistant database schema (PostgreSQL / Neon)
-- Plain SQL only. All tables, indexes, constraints, triggers, and views live here.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================================
-- 1. wedding
-- ============================================================================
CREATE TABLE wedding (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name         TEXT NOT NULL,
    wedding_date DATE NULL,
    venue        TEXT NULL,
    city         TEXT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE wedding IS 'Root record for the single wedding tracked by this database.';
COMMENT ON COLUMN wedding.id IS 'Primary key UUID.';
COMMENT ON COLUMN wedding.name IS 'Display name of the wedding, e.g. "Srivastava Wedding".';
COMMENT ON COLUMN wedding.wedding_date IS 'Main wedding day, e.g. 2027-02-15.';
COMMENT ON COLUMN wedding.venue IS 'Main wedding venue, e.g. "Royal Palace Garden".';
COMMENT ON COLUMN wedding.city IS 'City where the wedding takes place, e.g. "Jaipur".';
COMMENT ON COLUMN wedding.created_at IS 'Timestamp when the wedding record was created.';

-- ============================================================================
-- 2. members
-- ============================================================================
CREATE TABLE members (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id  UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    phone       TEXT NULL,
    role        TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member', 'viewer')),
    can_approve BOOLEAN NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_members_wedding_id ON members(wedding_id);
CREATE UNIQUE INDEX uq_members_wedding_lower_name ON members(wedding_id, lower(name));

COMMENT ON TABLE members IS 'Real people (never households) who chat with the bot.';
COMMENT ON COLUMN members.id IS 'Primary key UUID.';
COMMENT ON COLUMN members.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN members.name IS 'Person name, e.g. "Rajeev", "Anju".';
COMMENT ON COLUMN members.phone IS 'Optional phone number.';
COMMENT ON COLUMN members.role IS 'Access role: admin, member, or viewer.';
COMMENT ON COLUMN members.can_approve IS 'Whether this member may approve proposed changes.';
COMMENT ON COLUMN members.created_at IS 'Timestamp when the member was added.';

-- ============================================================================
-- 3. messages (append-only)
-- ============================================================================
CREATE TABLE messages (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    chat_id    UUID NOT NULL,
    member_id  UUID NULL REFERENCES members(id) ON DELETE SET NULL,
    role       TEXT NOT NULL CHECK (role IN ('user', 'bot')),
    text       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_messages_wedding_id ON messages(wedding_id);
CREATE INDEX idx_messages_member_id ON messages(member_id);
CREATE INDEX idx_messages_chat_created ON messages(chat_id, created_at);

COMMENT ON TABLE messages IS 'Append-only log of every chat message.';
COMMENT ON COLUMN messages.id IS 'Primary key UUID.';
COMMENT ON COLUMN messages.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN messages.chat_id IS 'Conversation thread UUID.';
COMMENT ON COLUMN messages.member_id IS 'FK to members; NULL when the sender is the bot.';
COMMENT ON COLUMN messages.role IS 'Sender role: user or bot.';
COMMENT ON COLUMN messages.text IS 'Raw message text exactly as sent.';
COMMENT ON COLUMN messages.created_at IS 'Timestamp when the message was recorded.';

-- ============================================================================
-- 4. chat_state
-- ============================================================================
CREATE TABLE chat_state (
    chat_id            UUID PRIMARY KEY,
    wedding_id         UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    member_id          UUID NULL REFERENCES members(id) ON DELETE SET NULL,
    pending            JSONB NULL,
    pending_expires_at TIMESTAMPTZ NULL,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_chat_state_pending_type CHECK (
        pending IS NULL OR pending->>'type' IN ('approval', 'question')
    )
);

CREATE INDEX idx_chat_state_wedding_id ON chat_state(wedding_id);
CREATE INDEX idx_chat_state_member_id ON chat_state(member_id);

COMMENT ON TABLE chat_state IS 'Bot memory of what each chat thread is currently waiting for.';
COMMENT ON COLUMN chat_state.chat_id IS 'Primary key: conversation thread UUID.';
COMMENT ON COLUMN chat_state.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN chat_state.member_id IS 'Acting member set by the session, never read from message text.';
COMMENT ON COLUMN chat_state.pending IS 'NULL or one pending item. Shapes: approval={"type":"approval","proposal":{...},"findings":[...]} | question={"type":"question","kind":"pick_option"|"missing_field","options":[...],"context":{...}}.';
COMMENT ON COLUMN chat_state.pending_expires_at IS 'Optional expiration timestamp for the pending item.';
COMMENT ON COLUMN chat_state.updated_at IS 'Timestamp when chat_state was last updated.';
COMMENT ON COLUMN chat_state.created_at IS 'Timestamp when chat_state was created.';

-- ============================================================================
-- 5. events
-- ============================================================================
CREATE TABLE events (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    event_date DATE NULL,
    start_time TIME NULL,
    end_time   TIME NULL,
    venue      TEXT NULL,
    guests_min INT NULL CHECK (guests_min >= 0),
    guests_max INT NULL CHECK (guests_max >= guests_min),
    status     TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'confirmed', 'cancelled')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_events_wedding_id ON events(wedding_id);
CREATE UNIQUE INDEX uq_events_wedding_lower_name ON events(wedding_id, lower(name));

COMMENT ON TABLE events IS 'Wedding events such as Haldi, Mehendi, Sangeet, Wedding, Reception.';
COMMENT ON COLUMN events.id IS 'Primary key UUID.';
COMMENT ON COLUMN events.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN events.name IS 'Event name, unique case-insensitively per wedding.';
COMMENT ON COLUMN events.event_date IS 'Date of the event.';
COMMENT ON COLUMN events.start_time IS 'Start time of the event.';
COMMENT ON COLUMN events.end_time IS 'End time of the event (end_time < start_time allowed for midnight crossing).';
COMMENT ON COLUMN events.venue IS 'Event venue.';
COMMENT ON COLUMN events.guests_min IS 'Minimum expected guest count (NULL if unknown).';
COMMENT ON COLUMN events.guests_max IS 'Maximum expected guest count (NULL if unknown; equal to guests_min for exact counts).';
COMMENT ON COLUMN events.status IS 'Event status: planned, confirmed, or cancelled.';
COMMENT ON COLUMN events.updated_at IS 'Timestamp when the event was last updated.';
COMMENT ON COLUMN events.created_at IS 'Timestamp when the event was created.';

-- ============================================================================
-- 6. vendors
-- ============================================================================
CREATE TABLE vendors (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id      UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    category        TEXT NULL,
    quote_amount    NUMERIC(12,2) NULL CHECK (quote_amount >= 0),
    quote_type      TEXT NULL CHECK (quote_type IN ('per_plate', 'total', 'per_hour')),
    is_written      BOOLEAN NOT NULL DEFAULT false,
    guest_cap       INT NULL,
    budget          NUMERIC(12,2) NULL,
    booking_status  TEXT NOT NULL DEFAULT 'inquiry' CHECK (booking_status IN ('inquiry', 'held', 'booked', 'cancelled')),
    hold_expires_at TIMESTAMPTZ NULL,
    curfew_time     TIME NULL,
    notes           TEXT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_vendors_id_wedding UNIQUE (id, wedding_id)
);

CREATE INDEX idx_vendors_wedding_id ON vendors(wedding_id);
CREATE UNIQUE INDEX uq_vendors_wedding_lower_name ON vendors(wedding_id, lower(name));

COMMENT ON TABLE vendors IS 'Vendors serving the wedding (caterer, decor, photographer, etc.).';
COMMENT ON COLUMN vendors.id IS 'Primary key UUID.';
COMMENT ON COLUMN vendors.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN vendors.name IS 'Vendor name, unique case-insensitively per wedding.';
COMMENT ON COLUMN vendors.category IS 'Vendor category, e.g. caterer, decor, photographer, band, pandit.';
COMMENT ON COLUMN vendors.quote_amount IS 'Quoted amount in INR.';
COMMENT ON COLUMN vendors.quote_type IS 'Quote basis: per_plate, total, or per_hour.';
COMMENT ON COLUMN vendors.is_written IS 'True if quote is written, false if verbal.';
COMMENT ON COLUMN vendors.guest_cap IS 'Maximum guests this vendor can serve.';
COMMENT ON COLUMN vendors.budget IS 'Family budget for this vendor in INR.';
COMMENT ON COLUMN vendors.booking_status IS 'Booking status: inquiry, held, booked, or cancelled.';
COMMENT ON COLUMN vendors.hold_expires_at IS 'Expiration timestamp if vendor is held.';
COMMENT ON COLUMN vendors.curfew_time IS 'Optional venue/vendor curfew time (e.g. 22:00).';
COMMENT ON COLUMN vendors.notes IS 'Free-text notes about the vendor.';
COMMENT ON COLUMN vendors.updated_at IS 'Timestamp when the vendor was last updated.';
COMMENT ON COLUMN vendors.created_at IS 'Timestamp when the vendor was created.';

-- ============================================================================
-- 7. event_vendors
-- ============================================================================
CREATE TABLE event_vendors (
    event_id   UUID NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    vendor_id  UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (event_id, vendor_id)
);

CREATE INDEX idx_event_vendors_event_id ON event_vendors(event_id);
CREATE INDEX idx_event_vendors_vendor_id ON event_vendors(vendor_id);

COMMENT ON TABLE event_vendors IS 'Junction table mapping which vendor serves which event.';
COMMENT ON COLUMN event_vendors.event_id IS 'FK to events.';
COMMENT ON COLUMN event_vendors.vendor_id IS 'FK to vendors.';
COMMENT ON COLUMN event_vendors.created_at IS 'Timestamp when the link was created.';

-- ============================================================================
-- 8. payments
-- ============================================================================
CREATE TABLE payments (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id        UUID NOT NULL REFERENCES wedding(id) ON DELETE CASCADE,
    vendor_id         UUID NOT NULL,
    paid_by           UUID NOT NULL REFERENCES members(id) ON DELETE RESTRICT,
    amount            NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    status            TEXT NOT NULL DEFAULT 'unverified' CHECK (status IN ('unverified', 'confirmed', 'disputed', 'reversed')),
    reference         TEXT NULL,
    method            TEXT NULL CHECK (method IN ('UPI', 'cash', 'bank')),
    paid_on           DATE NULL,
    source_message_id UUID NULL REFERENCES messages(id) ON DELETE SET NULL,
    reversal_of       UUID NULL REFERENCES payments(id) ON DELETE RESTRICT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_payments_vendor_wedding
        FOREIGN KEY (vendor_id, wedding_id) REFERENCES vendors(id, wedding_id) ON DELETE RESTRICT
);

CREATE INDEX idx_payments_wedding_id ON payments(wedding_id);
CREATE INDEX idx_payments_vendor_id ON payments(vendor_id);
CREATE INDEX idx_payments_paid_by ON payments(paid_by);
CREATE INDEX idx_payments_source_message_id ON payments(source_message_id);
CREATE INDEX idx_payments_reversal_of ON payments(reversal_of);
CREATE UNIQUE INDEX uq_payments_vendor_reference ON payments(vendor_id, reference) WHERE reference IS NOT NULL;
CREATE INDEX idx_payments_dup_check ON payments(vendor_id, amount, paid_on);

COMMENT ON TABLE payments IS 'One row per reported payment to a vendor.';
COMMENT ON COLUMN payments.id IS 'Primary key UUID.';
COMMENT ON COLUMN payments.wedding_id IS 'FK to wedding.';
COMMENT ON COLUMN payments.vendor_id IS 'FK to vendors (composite with wedding_id, ON DELETE RESTRICT).';
COMMENT ON COLUMN payments.paid_by IS 'FK to members: the person who paid.';
COMMENT ON COLUMN payments.amount IS 'Payment amount in INR (> 0).';
COMMENT ON COLUMN payments.status IS 'Payment status: unverified, confirmed, disputed, or reversed.';
COMMENT ON COLUMN payments.reference IS 'UPI / transaction reference ID.';
COMMENT ON COLUMN payments.method IS 'Payment method: UPI, cash, or bank.';
COMMENT ON COLUMN payments.paid_on IS 'Date payment occurred (NULL if unknown).';
COMMENT ON COLUMN payments.source_message_id IS 'FK to messages that reported this payment.';
COMMENT ON COLUMN payments.reversal_of IS 'Self-FK to the original payment if this is a reversal.';
COMMENT ON COLUMN payments.created_at IS 'Timestamp when the payment was recorded.';

-- ============================================================================
-- 9. ledger (append-only)
-- ============================================================================
CREATE TABLE ledger (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wedding_id        UUID NOT NULL REFERENCES wedding(id) ON DELETE RESTRICT,
    entity_type       TEXT NOT NULL CHECK (entity_type IN ('wedding', 'member', 'event', 'vendor', 'payment')),
    entity_id         UUID NOT NULL,
    action            TEXT NOT NULL CHECK (action IN ('create', 'update', 'merge', 'approve', 'reject', 'delete')),
    changes           JSONB NOT NULL,
    approved_by       UUID NULL REFERENCES members(id) ON DELETE RESTRICT,
    source_message_id UUID NULL REFERENCES messages(id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_ledger_wedding_created ON ledger(wedding_id, created_at DESC);
CREATE INDEX idx_ledger_entity ON ledger(entity_type, entity_id);
CREATE INDEX idx_ledger_approved_by ON ledger(approved_by);
CREATE INDEX idx_ledger_source_message_id ON ledger(source_message_id);

COMMENT ON TABLE ledger IS 'Append-only audit trail of approved changes.';
COMMENT ON COLUMN ledger.id IS 'Primary key UUID.';
COMMENT ON COLUMN ledger.wedding_id IS 'FK to wedding (ON DELETE RESTRICT).';
COMMENT ON COLUMN ledger.entity_type IS 'Target entity type: wedding, member, event, vendor, or payment.';
COMMENT ON COLUMN ledger.entity_id IS 'UUID of the affected entity.';
COMMENT ON COLUMN ledger.action IS 'Action taken: create, update, merge, approve, reject, or delete.';
COMMENT ON COLUMN ledger.changes IS 'JSONB array of field changes, e.g. [{"field":"date","old":"2027-02-14","new":"2027-02-15"}].';
COMMENT ON COLUMN ledger.approved_by IS 'FK to members who approved the change.';
COMMENT ON COLUMN ledger.source_message_id IS 'FK to messages that triggered the change.';
COMMENT ON COLUMN ledger.created_at IS 'Timestamp when the ledger entry was recorded.';

-- ============================================================================
-- Append-only triggers for messages and ledger
-- ============================================================================
CREATE OR REPLACE FUNCTION prevent_append_only_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table % is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_messages_append_only
    BEFORE UPDATE OR DELETE ON messages
    FOR EACH ROW EXECUTE FUNCTION prevent_append_only_mutation();

CREATE TRIGGER trg_ledger_append_only
    BEFORE UPDATE OR DELETE ON ledger
    FOR EACH ROW EXECUTE FUNCTION prevent_append_only_mutation();

-- ============================================================================
-- View: vendor_balances
-- ============================================================================
CREATE OR REPLACE VIEW vendor_balances AS
SELECT
    v.id AS vendor_id,
    v.wedding_id,
    v.name AS vendor_name,
    v.quote_amount,
    v.quote_type,
    COALESCE(SUM(p.amount) FILTER (WHERE p.status = 'confirmed'), 0)::NUMERIC(12,2) AS confirmed_paid,
    COALESCE(SUM(p.amount) FILTER (WHERE p.status = 'unverified'), 0)::NUMERIC(12,2) AS unverified_paid,
    CASE
        WHEN v.quote_type = 'total' AND v.quote_amount IS NOT NULL THEN
            (v.quote_amount - COALESCE(SUM(p.amount) FILTER (WHERE p.status = 'confirmed'), 0))::NUMERIC(12,2)
        ELSE NULL
    END AS remaining
FROM vendors v
LEFT JOIN payments p ON p.vendor_id = v.id
GROUP BY v.id, v.wedding_id, v.name, v.quote_amount, v.quote_type;

COMMENT ON VIEW vendor_balances IS 'Computed vendor payment totals (confirmed_paid, unverified_paid, and remaining for total-quote vendors).';
