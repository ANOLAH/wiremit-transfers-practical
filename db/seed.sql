-- Sample customers, recipients, and transfers for Wiremit.
--
-- Run after db/schema.sql:
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f db/seed.sql
--
-- Safe to run again: it empties the three tables, then reloads them.
-- Timestamps are relative to the moment you run this file, in Africa/Harare,
-- so the questions in db/queries.sql keep matching after the clock moves.
--
-- Money is USD. The fee column is sample data only. The table rule is just
-- fee >= 2.00; a later API will own the real fee formula. The samples follow:
--   amount <=  25.00 -> fee 2.00  (the minimum, on the constraint boundary)
--   amount <= 100.00 -> fee 2.50
--   amount <= 400.00 -> fee 5.00
--   amount >  400.00 -> fee 8.00
-- Amounts 10.00 and 1000.00 are included because those are the inclusive limits.

SET TIME ZONE 'Africa/Harare';

BEGIN;

TRUNCATE TABLE transfers, recipients, customers RESTART IDENTITY;

INSERT INTO customers (full_name, email, phone, created_at)
VALUES
    ('Tendai Moyo',       'tendai.moyo@example.com',       '+263772100001', now() - INTERVAL '100 days'),
    ('Rudo Ndlovu',       'rudo.ndlovu@example.com',       '+263712300002', now() - INTERVAL '80 days'),
    ('Tafadzwa Sibanda',  'tafadzwa.sibanda@example.com',  '+263782400003', now() - INTERVAL '50 days'),
    -- Registered and saved a recipient, but has never sent a transfer.
    ('Chipo Mutasa',      'chipo.mutasa@example.com',      '+263773500004', now() - INTERVAL '2 days');

INSERT INTO recipients (customer_id, full_name, account_number, bank_or_wallet, created_at)
SELECT
    c.id,
    v.full_name,
    v.account_number,
    v.bank_or_wallet,
    v.created_at
FROM (
    VALUES
        ('tendai.moyo@example.com',      'Grace Moyo',      '0774111001',    'EcoCash',       now() - INTERVAL '90 days'),
        ('tendai.moyo@example.com',      'Farai Moyo',      '0214001234567', 'CBZ Bank',      now() - INTERVAL '90 days'),
        ('rudo.ndlovu@example.com',      'Sekai Ndlovu',    '0774222002',    'InnBucks',      now() - INTERVAL '70 days'),
        ('rudo.ndlovu@example.com',      'Blessing Dube',   '9140002233441', 'Stanbic Bank',  now() - INTERVAL '70 days'),
        ('tafadzwa.sibanda@example.com', 'Nomsa Sibanda',   '1002456789012', 'CABS',          now() - INTERVAL '45 days'),
        ('tafadzwa.sibanda@example.com', 'Tinashe Ncube',   '2003789012345', 'Steward Bank',  now() - INTERVAL '45 days'),
        ('chipo.mutasa@example.com',     'Rutendo Mutasa',  '0774333003',    'EcoCash',       now() - INTERVAL '1 day')
) AS v(customer_email, full_name, account_number, bank_or_wallet, created_at)
JOIN customers AS c ON c.email = v.customer_email;

-- when_label is not a column. It only chooses a timestamp that stays valid
-- on whatever day this file is loaded:
--   last_month_*       a day inside the previous calendar month
--   this_month_early   a quarter of the way from the 1st of this month until now
--   this_month_mid     halfway from the 1st of this month until now
--   pending_old_*      PENDING and strictly older than 1 hour
--   pending_recent_*   PENDING and inside the last 10 minutes
INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status, created_at)
SELECT
    c.id,
    rec.id,
    v.amount::numeric(10, 2),
    v.fee::numeric(10, 2),
    v.total::numeric(10, 2),
    v.status,
    CASE v.when_label
        WHEN 'last_month_early' THEN
            (date_trunc('month', now()) - INTERVAL '1 month') + INTERVAL '6 days 9 hours'
        WHEN 'last_month_mid' THEN
            (date_trunc('month', now()) - INTERVAL '1 month') + INTERVAL '14 days 11 hours'
        WHEN 'last_month_late' THEN
            (date_trunc('month', now()) - INTERVAL '1 month') + INTERVAL '22 days 15 hours'
        WHEN 'this_month_early' THEN
            date_trunc('month', now()) + ((now() - date_trunc('month', now())) / 4)
        WHEN 'this_month_mid' THEN
            date_trunc('month', now()) + ((now() - date_trunc('month', now())) / 2)
        WHEN 'pending_old_3h' THEN
            now() - INTERVAL '3 hours'
        WHEN 'pending_old_90m' THEN
            now() - INTERVAL '90 minutes'
        WHEN 'pending_recent_4m' THEN
            now() - INTERVAL '4 minutes'
        WHEN 'pending_recent_7m' THEN
            now() - INTERVAL '7 minutes'
        WHEN 'paid_recent_25m' THEN
            now() - INTERVAL '25 minutes'
        WHEN 'failed_recent_2h' THEN
            now() - INTERVAL '2 hours'
    END
FROM (
    VALUES
        -- Tendai: history last month, plus an old pending and a fresh pending.
        ('tendai.moyo@example.com',      '0774111001',    'EcoCash',       50.00,  2.50,  52.50,  'PAID',      'last_month_early'),
        ('tendai.moyo@example.com',      '0214001234567', 'CBZ Bank',     200.00,  5.00, 205.00,  'PAID',      'last_month_mid'),
        ('tendai.moyo@example.com',      '0774111001',    'EcoCash',       75.00,  2.50,  77.50,  'PENDING',   'pending_old_3h'),
        ('tendai.moyo@example.com',      '0214001234567', 'CBZ Bank',     150.00,  5.00, 155.00,  'PENDING',   'pending_recent_4m'),
        ('tendai.moyo@example.com',      '0774111001',    'EcoCash',       10.00,  2.00,  12.00,  'PAID',      'this_month_mid'),
        -- Rudo: includes both amount limits (see the 1000.00 row) and a cancellation.
        ('rudo.ndlovu@example.com',      '0774222002',    'InnBucks',     320.00,  5.00, 325.00,  'PAID',      'this_month_early'),
        ('rudo.ndlovu@example.com',      '9140002233441', 'Stanbic Bank', 1000.00, 8.00, 1008.00, 'PAID',      'this_month_mid'),
        ('rudo.ndlovu@example.com',      '0774222002',    'InnBucks',      25.00,  2.00,  27.00,  'FAILED',    'failed_recent_2h'),
        ('rudo.ndlovu@example.com',      '9140002233441', 'Stanbic Bank',  80.00,  2.50,  82.50,  'CANCELLED', 'last_month_late'),
        ('rudo.ndlovu@example.com',      '0774222002',    'InnBucks',     250.00,  5.00, 255.00,  'PENDING',   'pending_recent_7m'),
        -- Tafadzwa: current-month activity only.
        ('tafadzwa.sibanda@example.com', '1002456789012', 'CABS',         120.00,  5.00, 125.00,  'PAID',      'paid_recent_25m'),
        ('tafadzwa.sibanda@example.com', '2003789012345', 'Steward Bank',  40.00,  2.50,  42.50,  'FAILED',    'this_month_early'),
        ('tafadzwa.sibanda@example.com', '1002456789012', 'CABS',         500.00,  8.00, 508.00,  'PENDING',   'pending_old_90m'),
        ('tafadzwa.sibanda@example.com', '2003789012345', 'Steward Bank',  15.00,  2.00,  17.00,  'CANCELLED', 'this_month_mid')
        -- Chipo Mutasa has a saved recipient and no rows here.
) AS v(customer_email, account_number, bank_or_wallet, amount, fee, total, status, when_label)
JOIN customers AS c ON c.email = v.customer_email
JOIN recipients AS rec
    ON rec.customer_id = c.id
   AND rec.account_number = v.account_number
   AND rec.bank_or_wallet = v.bank_or_wallet;

-- Fail the load if a join above dropped a row or a timestamp landed in the wrong window.
DO $$
DECLARE
    quiet_customers integer;
BEGIN
    IF (SELECT count(*) FROM customers) <> 4 THEN
        RAISE EXCEPTION 'seed: expected 4 customers';
    END IF;

    IF (SELECT count(*) FROM recipients) <> 7 THEN
        RAISE EXCEPTION 'seed: expected 7 recipients';
    END IF;

    IF (SELECT count(*) FROM transfers) <> 14 THEN
        RAISE EXCEPTION 'seed: expected 14 transfers';
    END IF;

    SELECT count(*)
      INTO quiet_customers
      FROM customers AS c
     WHERE NOT EXISTS (
         SELECT 1 FROM transfers AS t WHERE t.customer_id = c.id
     );

    IF quiet_customers <> 1 THEN
        RAISE EXCEPTION 'seed: expected exactly one customer with no transfers';
    END IF;

    IF (SELECT count(DISTINCT status) FROM transfers) <> 4 THEN
        RAISE EXCEPTION 'seed: expected all four transfer statuses';
    END IF;

    IF (
        SELECT count(*)
          FROM transfers
         WHERE status = 'PENDING'
           AND created_at < now() - INTERVAL '1 hour'
    ) < 1 THEN
        RAISE EXCEPTION 'seed: expected a PENDING transfer older than 1 hour';
    END IF;

    IF (
        SELECT count(*)
          FROM transfers
         WHERE status = 'PENDING'
           AND created_at >= now() - INTERVAL '10 minutes'
    ) < 1 THEN
        RAISE EXCEPTION 'seed: expected a PENDING transfer from the last 10 minutes';
    END IF;

    IF (
        SELECT count(*)
          FROM transfers
         WHERE created_at >= date_trunc('month', now())
           AND created_at < date_trunc('month', now()) + INTERVAL '1 month'
    ) < 1 THEN
        RAISE EXCEPTION 'seed: expected a transfer in the current month';
    END IF;

    IF (
        SELECT count(*)
          FROM transfers
         WHERE created_at >= date_trunc('month', now()) - INTERVAL '1 month'
           AND created_at < date_trunc('month', now())
    ) < 1 THEN
        RAISE EXCEPTION 'seed: expected a transfer in the previous month';
    END IF;
END $$;

COMMIT;
