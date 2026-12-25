-- Verification script for db/schema.sql + db/seed.sql
-- Prints PASS or FAIL for each check.

DO $$
DECLARE
    v_wedding_id     UUID;
    v_other_wedding  UUID;
    v_member_id      UUID;
    v_vendor_id      UUID;
    v_msg_id         UUID;
    v_ledger_id      UUID;
    v_confirmed      NUMERIC(12,2);
    v_remaining      NUMERIC(12,2);
BEGIN
    SELECT id INTO v_wedding_id FROM wedding WHERE name = 'Srivastava Wedding' LIMIT 1;
    SELECT id INTO v_member_id FROM members WHERE wedding_id = v_wedding_id AND lower(name) = 'anju' LIMIT 1;
    SELECT id INTO v_vendor_id FROM vendors WHERE wedding_id = v_wedding_id AND lower(name) = 'gulmohar decor' LIMIT 1;

    -- 1. Duplicate lower(name) event must FAIL
    BEGIN
        INSERT INTO events (wedding_id, name) VALUES (v_wedding_id, 'WEDDING');
        RAISE NOTICE 'FAIL: duplicate lower(name) event was allowed';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS: duplicate lower(name) event rejected';
    END;

    -- 2. guests_min > guests_max must FAIL
    BEGIN
        INSERT INTO events (wedding_id, name, guests_min, guests_max) VALUES (v_wedding_id, 'BadGuests', 450, 400);
        RAISE NOTICE 'FAIL: guests_min > guests_max was allowed';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: guests_min > guests_max rejected';
    END;

    -- 3a. payment amount 0 must FAIL
    BEGIN
        INSERT INTO payments (wedding_id, vendor_id, paid_by, amount) VALUES (v_wedding_id, v_vendor_id, v_member_id, 0);
        RAISE NOTICE 'FAIL: payment amount 0 was allowed';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: payment amount 0 rejected';
    END;

    -- 3b. payment amount -5 must FAIL
    BEGIN
        INSERT INTO payments (wedding_id, vendor_id, paid_by, amount) VALUES (v_wedding_id, v_vendor_id, v_member_id, -5);
        RAISE NOTICE 'FAIL: payment amount -5 was allowed';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: payment amount -5 rejected';
    END;

    -- 4. payment status 'paid' must FAIL
    BEGIN
        INSERT INTO payments (wedding_id, vendor_id, paid_by, amount, status) VALUES (v_wedding_id, v_vendor_id, v_member_id, 100, 'paid');
        RAISE NOTICE 'FAIL: invalid payment status ''paid'' was allowed';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: invalid payment status ''paid'' rejected';
    END;

    -- 5. duplicate (vendor_id, reference) must FAIL
    BEGIN
        INSERT INTO payments (wedding_id, vendor_id, paid_by, amount, reference) VALUES (v_wedding_id, v_vendor_id, v_member_id, 100, 'UTR123');
        RAISE NOTICE 'FAIL: duplicate vendor reference was allowed';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS: duplicate vendor reference rejected';
    END;

    -- 6. payment whose vendor belongs to a different wedding must FAIL
    INSERT INTO wedding (name) VALUES ('Other Wedding') RETURNING id INTO v_other_wedding;
    BEGIN
        INSERT INTO payments (wedding_id, vendor_id, paid_by, amount) VALUES (v_other_wedding, v_vendor_id, v_member_id, 100);
        RAISE NOTICE 'FAIL: cross-wedding payment was allowed';
    EXCEPTION WHEN restrict_violation OR foreign_key_violation THEN
        RAISE NOTICE 'PASS: cross-wedding payment rejected';
    END;
    DELETE FROM wedding WHERE id = v_other_wedding;

    -- 7a. UPDATE / DELETE on messages must FAIL
    INSERT INTO messages (wedding_id, chat_id, member_id, role, text)
    VALUES (v_wedding_id, gen_random_uuid(), v_member_id, 'user', 'test')
    RETURNING id INTO v_msg_id;

    BEGIN
        UPDATE messages SET text = 'tampered' WHERE id = v_msg_id;
        RAISE NOTICE 'FAIL: UPDATE on messages was allowed';
    EXCEPTION WHEN raise_exception THEN
        RAISE NOTICE 'PASS: UPDATE on messages rejected';
    END;

    BEGIN
        DELETE FROM messages WHERE id = v_msg_id;
        RAISE NOTICE 'FAIL: DELETE on messages was allowed';
    EXCEPTION WHEN raise_exception THEN
        RAISE NOTICE 'PASS: DELETE on messages rejected';
    END;

    -- 7b. UPDATE / DELETE on ledger must FAIL
    INSERT INTO ledger (wedding_id, entity_type, entity_id, action, changes)
    VALUES (v_wedding_id, 'vendor', v_vendor_id, 'create', '[]'::jsonb)
    RETURNING id INTO v_ledger_id;

    BEGIN
        UPDATE ledger SET action = 'delete' WHERE id = v_ledger_id;
        RAISE NOTICE 'FAIL: UPDATE on ledger was allowed';
    EXCEPTION WHEN raise_exception THEN
        RAISE NOTICE 'PASS: UPDATE on ledger rejected';
    END;

    BEGIN
        DELETE FROM ledger WHERE id = v_ledger_id;
        RAISE NOTICE 'FAIL: DELETE on ledger was allowed';
    EXCEPTION WHEN raise_exception THEN
        RAISE NOTICE 'PASS: DELETE on ledger rejected';
    END;

    -- 8. DELETE a vendor that has payments must FAIL
    BEGIN
        DELETE FROM vendors WHERE id = v_vendor_id;
        RAISE NOTICE 'FAIL: DELETE vendor with payments was allowed';
    EXCEPTION WHEN restrict_violation OR foreign_key_violation THEN
        RAISE NOTICE 'PASS: DELETE vendor with payments rejected';
    END;

    -- 9. vendor_balances check for Gulmohar Decor
    SELECT confirmed_paid, remaining
    INTO v_confirmed, v_remaining
    FROM vendor_balances
    WHERE vendor_id = v_vendor_id;

    IF v_confirmed = 25000.00 AND v_remaining = 25000.00 THEN
        RAISE NOTICE 'PASS: Gulmohar Decor vendor_balances shows confirmed_paid=25000.00, remaining=25000.00';
    ELSE
        RAISE NOTICE 'FAIL: Gulmohar Decor vendor_balances got confirmed_paid=%, remaining=%', v_confirmed, v_remaining;
    END IF;
END $$;
