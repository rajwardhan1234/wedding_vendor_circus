-- Demo seed data for Srivastava Wedding
BEGIN;

WITH w AS (
    INSERT INTO wedding (name, wedding_date, venue, city)
    VALUES ('Srivastava Wedding', '2027-02-15', 'Royal Palace Garden', 'Jaipur')
    RETURNING id
),
m_rajeev AS (
    INSERT INTO members (wedding_id, name, role, can_approve)
    SELECT id, 'Rajeev', 'admin', true FROM w
    RETURNING id, wedding_id
),
m_anju AS (
    INSERT INTO members (wedding_id, name, role, can_approve)
    SELECT id, 'Anju', 'member', false FROM w
    RETURNING id, wedding_id
),
e_haldi AS (
    INSERT INTO events (wedding_id, name, event_date, start_time, end_time, venue, guests_min, guests_max, status)
    SELECT id, 'Haldi', '2027-02-13', '10:00', '13:00', 'Farmhouse', 100, 100, 'planned' FROM w
    RETURNING id
),
e_sangeet AS (
    INSERT INTO events (wedding_id, name, event_date, start_time, end_time, venue, guests_min, guests_max, status)
    SELECT id, 'Sangeet', '2027-02-14', '19:00', '23:59', 'Royal Palace Garden', 400, 400, 'planned' FROM w
    RETURNING id
),
e_wedding AS (
    INSERT INTO events (wedding_id, name, event_date, start_time, end_time, venue, guests_min, guests_max, status)
    SELECT id, 'Wedding', '2027-02-15', NULL, NULL, 'Royal Palace Garden', 400, 450, 'planned' FROM w
    RETURNING id
),
v_annapurna AS (
    INSERT INTO vendors (wedding_id, name, category, quote_amount, quote_type, guest_cap)
    SELECT id, 'Annapurna Caterers', 'caterer', 1150.00, 'per_plate', 350 FROM w
    RETURNING id, wedding_id
),
v_gulmohar AS (
    INSERT INTO vendors (wedding_id, name, category, quote_amount, quote_type, budget)
    SELECT id, 'Gulmohar Decor', 'decor', 50000.00, 'total', 50000.00 FROM w
    RETURNING id, wedding_id
),
ev_links AS (
    INSERT INTO event_vendors (event_id, vendor_id)
    SELECT e_sangeet.id, v_annapurna.id FROM e_sangeet, v_annapurna
    UNION ALL
    SELECT e_wedding.id, v_annapurna.id FROM e_wedding, v_annapurna
    UNION ALL
    SELECT e_wedding.id, v_gulmohar.id FROM e_wedding, v_gulmohar
    RETURNING event_id
)
INSERT INTO payments (wedding_id, vendor_id, paid_by, amount, status, reference)
SELECT v_gulmohar.wedding_id, v_gulmohar.id, m_anju.id, 25000.00, 'confirmed', 'UTR123'
FROM v_gulmohar, m_anju;

COMMIT;
