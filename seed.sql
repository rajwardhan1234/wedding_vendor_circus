-- Problem 40: The Wedding Vendor Circus - Seed Data
-- Rajeev Srivastava's daughter Neha's wedding in Lucknow (7 weeks out)

DO $$
DECLARE
    v_family_id UUID := '11111111-1111-1111-1111-111111111111';
    v_rajeev_id UUID := '22222222-2222-2222-2222-222222222221';
    v_anju_id   UUID := '22222222-2222-2222-2222-222222222222';
    v_bro_id    UUID := '22222222-2222-2222-2222-222222222223';
    v_neha_id   UUID := '22222222-2222-2222-2222-222222222224';

    v_sangeet_id UUID := '33333333-3333-3333-3333-333333333333';
    v_wedding_id UUID := '33333333-3333-3333-3333-333333333334';

    v_caterer_id  UUID := '44444444-4444-4444-4444-444444444401';
    v_decor_id    UUID := '44444444-4444-4444-4444-444444444402';
    v_tent_id     UUID := '44444444-4444-4444-4444-444444444403';
    v_photo_id    UUID := '44444444-4444-4444-4444-444444444404';
    v_mehendi_id  UUID := '44444444-4444-4444-4444-444444444405';
    v_dj_id       UUID := '44444444-4444-4444-4444-444444444406';
    v_band_id     UUID := '44444444-4444-4444-4444-444444444407';
    v_pandit_id   UUID := '44444444-4444-4444-4444-444444444408';
    v_florist_id  UUID := '44444444-4444-4444-4444-444444444409';
    v_lights_id   UUID := '44444444-4444-4444-4444-444444444410';
    v_trans_id    UUID := '44444444-4444-4444-4444-444444444411';
    v_hotel_id    UUID := '44444444-4444-4444-4444-444444444412';
BEGIN
    -- 1. Family
    INSERT INTO families (id, name, city, wedding_date)
    VALUES (v_family_id, 'Srivastava Family', 'Lucknow', CURRENT_DATE + INTERVAL '49 days')
    ON CONFLICT (id) DO NOTHING;

    -- 2. Family Members
    INSERT INTO family_members (id, family_id, name, role) VALUES
        (v_rajeev_id, v_family_id, 'Rajeev', 'father'),
        (v_anju_id,   v_family_id, 'Anju',   'mother'),
        (v_bro_id,    v_family_id, 'Brother','uncle'),
        (v_neha_id,   v_family_id, 'Neha',   'bride')
    ON CONFLICT (id) DO NOTHING;

    -- 3. Events
    INSERT INTO events (id, family_id, name, event_date, start_time, end_time, venue, expected_guests) VALUES
        ('33333333-3333-3333-3333-333333333331', v_family_id, 'Haldi',     CURRENT_DATE + INTERVAL '47 days', '10:00', '13:00', 'Home Lawn', 120),
        ('33333333-3333-3333-3333-333333333332', v_family_id, 'Mehendi',   CURRENT_DATE + INTERVAL '47 days', '16:00', '20:00', 'Home Lawn', 60),
        (v_sangeet_id,                           v_family_id, 'Sangeet',   CURRENT_DATE + INTERVAL '48 days', '19:00', '22:00', 'Venue A (Music till 10pm)', 250),
        (v_wedding_id,                           v_family_id, 'Wedding',   CURRENT_DATE + INTERVAL '49 days', '19:00', '01:15', 'Venue B (Muhurat 11:42pm + 1.5h)', 420),
        ('33333333-3333-3333-3333-333333333335', v_family_id, 'Reception', CURRENT_DATE + INTERVAL '50 days', '19:30', '23:30', 'Venue B', 420)
    ON CONFLICT (id) DO NOTHING;

    -- 4. 12 Vendors
    INSERT INTO vendors (id, family_id, name, category, status, priority) VALUES
        (v_caterer_id, v_family_id, 'Annapurna Caterers',       'caterer',      'confirmed',     'high'),
        (v_decor_id,   v_family_id, 'Gulmohar Decor',           'decorator',    'confirmed',     'high'),
        (v_tent_id,    v_family_id, 'Raunak Tent House',        'tent',         'unconfirmed',   'high'),
        (v_photo_id,   v_family_id, 'Shutterbug Studio',        'photographer', 'pending_reply', 'high'),
        (v_mehendi_id, v_family_id, 'Mehendi by Rukhsar',       'mehendi',      'confirmed',     'medium'),
        (v_dj_id,      v_family_id, 'DJ Vicky',                 'dj',           'confirmed',     'medium'),
        (v_band_id,    v_family_id, 'Lucknow Royal Band',       'band',         'unconfirmed',   'low'),
        (v_pandit_id,  v_family_id, 'Pandit ji',                'pandit',       'confirmed',     'high'),
        (v_florist_id, v_family_id, 'Awadh Florists',           'florist',      'unconfirmed',   'low'),
        (v_lights_id,  v_family_id, 'Roshni Lights',            'lights',       'confirmed',     'high'),
        (v_trans_id,   v_family_id, 'Sahu Travels',             'transport',    'unconfirmed',   'low'),
        (v_hotel_id,   v_family_id, 'Hotel Kesar Inn',          'hotel',        'pending_reply', 'high')
    ON CONFLICT (id) DO NOTHING;

    -- 5. Quotes (reflecting messy Problem 40 data)
    INSERT INTO vendor_quotes (family_id, vendor_id, event_id, amount, rate_type, quoted_pax, terms, is_written) VALUES
        (v_family_id, v_caterer_id, v_wedding_id, 1150,  'per_plate', 300, '{"note": "Above 350 pax rate will be revised. 30% advance."}'::jsonb, TRUE),
        (v_family_id, v_mehendi_id, NULL,         200,   'per_hand',  40,  '{"bride_package": 21000, "artists": 2}'::jsonb, TRUE),
        (v_family_id, v_dj_id,      v_sangeet_id, 35000, 'flat',      NULL,'{"hours": 6, "extra_hour": 6000, "sound_permission": "family"}'::jsonb, TRUE),
        (v_family_id, v_tent_id,    NULL,         NULL,  'verbal',    NULL,'{"note": "Sab ho jayega bhaiya, rate baad mein dekh lenge."}'::jsonb, FALSE),
        (v_family_id, v_lights_id,  v_wedding_id, 25000, 'flat',      NULL,'{"end_time": "23:00"}'::jsonb, TRUE);

    -- 6. Payments (including the ₹25k x 2 Gulmohar Decor ambiguity)
    INSERT INTO payments (family_id, vendor_id, paid_by_member_id, amount, payment_method, payment_type, status, paid_at) VALUES
        (v_family_id, v_caterer_id, v_rajeev_id, 103500, 'UPI', 'advance', 'confirmed',   NOW() - INTERVAL '10 days'),
        (v_family_id, v_decor_id,   v_anju_id,   25000,  'UPI', 'advance', 'confirmed',   NOW() - INTERVAL '7 days'),
        (v_family_id, v_decor_id,   v_rajeev_id, 25000,  'UPI', 'advance', 'unconfirmed', NOW() - INTERVAL '7 days');

    -- 7. Deadlines
    INSERT INTO deadlines (family_id, vendor_id, title, due_at, priority, status) VALUES
        (v_family_id, v_photo_id, 'Reply to Shutterbug Studio for Sangeet date', NOW() - INTERVAL '3 days', 'high', 'pending'),
        (v_family_id, v_hotel_id, 'Confirm 20 rooms at Hotel Kesar Inn before release', NOW() + INTERVAL '2 days', 'high', 'pending');
END $$;
