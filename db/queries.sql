-- Answers for the three reporting questions.
--
-- Run after db/schema.sql and db/seed.sql:
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f db/queries.sql
--
-- Africa/Harare is the business calendar (CAT, UTC+2, no daylight saving).
-- The same time zone needs to be set when the API runs these filters, or a
-- transfer just after midnight in Harare can fall into the neighbouring UTC month.

SET TIME ZONE 'Africa/Harare';

-- (a) PENDING transfers that have been waiting strictly longer than one hour.
-- Oldest first: that is the order an ops queue would work through them.
-- transfers_status_created_at_idx matches this filter (status equality, then
-- a created_at range).
SELECT
    t.id AS transfer_id,
    c.full_name AS customer_name,
    r.full_name AS recipient_name,
    t.amount,
    t.fee,
    t.total,
    t.status,
    t.created_at,
    now() - t.created_at AS waiting_for
FROM transfers AS t
JOIN customers AS c ON c.id = t.customer_id
JOIN recipients AS r ON r.id = t.recipient_id
WHERE t.status = 'PENDING'
  AND t.created_at < now() - INTERVAL '1 hour'
ORDER BY t.created_at;

-- (b) Send amount and fees per customer for the current calendar month.
-- The half-open range starts at midnight on the 1st and stops before midnight
-- on the 1st of next month, so the 1st is included and next month is excluded.
-- Every status is included, because the question is about transfers created
-- this month. Restrict to status = 'PAID' if the report should be collected
-- funds only.
-- Customers with no transfer this month are absent. Highest send amount first.
SELECT
    c.id AS customer_id,
    c.full_name AS customer_name,
    sum(t.amount)::numeric(12, 2) AS total_amount,
    sum(t.fee)::numeric(12, 2) AS total_fees
FROM customers AS c
JOIN transfers AS t ON t.customer_id = c.id
WHERE t.created_at >= date_trunc('month', now())
  AND t.created_at < date_trunc('month', now()) + INTERVAL '1 month'
GROUP BY c.id, c.full_name
ORDER BY total_amount DESC, c.full_name;

-- (c) Customers who have never sent a transfer.
-- NOT EXISTS is the direct form of "no row in transfers for this customer".
-- Chipo Mutasa is the seeded example: she has a recipient and zero transfers.
SELECT
    c.id,
    c.full_name,
    c.email,
    c.phone,
    c.created_at
FROM customers AS c
WHERE NOT EXISTS (
    SELECT 1
    FROM transfers AS t
    WHERE t.customer_id = c.id
)
ORDER BY c.full_name;
