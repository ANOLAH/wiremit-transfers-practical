-- Wiremit transfers schema (PostgreSQL).
--
-- Apply on an empty database:
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f db/schema.sql
--
-- Amounts are US dollars. NUMERIC is exact decimal arithmetic.
-- FLOAT and DOUBLE would round cents (for example 0.10) and must not be used.
-- TIMESTAMPTZ stores an absolute point in time. The calendar month is decided
-- later, in the session time zone (Africa/Harare in the seed and the queries).
--
-- This script does not drop existing tables. Load it once, then load db/seed.sql.

BEGIN;

-- A customer is the person sending money.
CREATE TABLE customers (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name   TEXT        NOT NULL,
    email       TEXT        NOT NULL,
    phone       TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT customers_full_name_not_blank CHECK (length(trim(full_name)) > 0),
    CONSTRAINT customers_phone_not_blank     CHECK (length(trim(phone)) > 0),
    -- Store emails in lowercase. UNIQUE alone treats "Ann@x.com" and
    -- "ann@x.com" as different addresses.
    CONSTRAINT customers_email_lowercase     CHECK (email = lower(email)),
    CONSTRAINT customers_email_has_at        CHECK (position('@' IN email) > 1),
    CONSTRAINT customers_email_unique        UNIQUE (email)
);

-- A recipient is a payout destination saved by one customer.
-- account_number is TEXT so a leading zero (EcoCash "077...") is preserved.
CREATE TABLE recipients (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id     BIGINT      NOT NULL,
    full_name       TEXT        NOT NULL,
    account_number  TEXT        NOT NULL,
    bank_or_wallet  TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT recipients_full_name_not_blank      CHECK (length(trim(full_name)) > 0),
    CONSTRAINT recipients_account_number_not_blank CHECK (length(trim(account_number)) > 0),
    CONSTRAINT recipients_bank_or_wallet_not_blank CHECK (length(trim(bank_or_wallet)) > 0),
    CONSTRAINT recipients_customer_fk
        FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,
    -- One saved account per customer, bank/wallet, and account number.
    CONSTRAINT recipients_account_unique
        UNIQUE (customer_id, bank_or_wallet, account_number),
    -- Lets transfers reference (id, customer_id) together. id is already unique;
    -- this extra unique key is the target of the composite foreign key below.
    CONSTRAINT recipients_id_customer_unique
        UNIQUE (id, customer_id)
);

-- One remittance. The customer pays amount + fee.
CREATE TABLE transfers (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id   BIGINT        NOT NULL,
    recipient_id  BIGINT        NOT NULL,
    amount        NUMERIC(10, 2) NOT NULL,
    fee           NUMERIC(10, 2) NOT NULL,
    total         NUMERIC(10, 2) NOT NULL,
    status        TEXT          NOT NULL,
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),

    -- Both ends are inclusive: 10.00 and 1000.00 are valid send amounts.
    CONSTRAINT transfers_amount_range
        CHECK (amount BETWEEN 10.00 AND 1000.00),
    CONSTRAINT transfers_fee_min
        CHECK (fee >= 2.00),
    CONSTRAINT transfers_total_equals_amount_plus_fee
        CHECK (total = amount + fee),
    CONSTRAINT transfers_status_allowed
        CHECK (status IN ('PENDING', 'PAID', 'FAILED', 'CANCELLED')),
    CONSTRAINT transfers_customer_fk
        FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,
    CONSTRAINT transfers_recipient_fk
        FOREIGN KEY (recipient_id) REFERENCES recipients (id) ON DELETE RESTRICT,
    -- The simple recipient FK proves the recipient exists.
    -- This one proves that recipient belongs to the same customer.
    CONSTRAINT transfers_recipient_belongs_to_customer_fk
        FOREIGN KEY (recipient_id, customer_id)
        REFERENCES recipients (id, customer_id)
        ON DELETE RESTRICT
);

-- PostgreSQL does not index foreign-key columns automatically.
-- These indexes support joins and the check Postgres runs when a parent row
-- is deleted ("is this customer still referenced?").
--
-- recipients.customer_id is also the leading column of recipients_account_unique,
-- so that unique index could serve the same lookups. The explicit index is kept
-- so every foreign key has an obvious index.

CREATE INDEX recipients_customer_id_idx
    ON recipients (customer_id);

CREATE INDEX transfers_customer_id_idx
    ON transfers (customer_id);

CREATE INDEX transfers_recipient_id_idx
    ON transfers (recipient_id);

-- Pending queue and status screens filter with status = '...' and then a
-- created_at range or sort. Equality column first, range column second.
-- A partial index WHERE status = 'PENDING' would be smaller if only the
-- pending queue were hot; this index also serves the other statuses.
CREATE INDEX transfers_status_created_at_idx
    ON transfers (status, created_at);

COMMENT ON TABLE customers IS 'Person who sends money through Wiremit.';
COMMENT ON TABLE recipients IS 'Payout destination saved by one customer.';
COMMENT ON TABLE transfers IS 'One USD remittance from a customer to one of their recipients.';

COMMENT ON COLUMN transfers.amount IS 'USD send amount. Inclusive range 10.00 to 1000.00.';
COMMENT ON COLUMN transfers.fee    IS 'USD fee. Minimum 2.00.';
COMMENT ON COLUMN transfers.total  IS 'USD. Always amount + fee.';
COMMENT ON COLUMN transfers.status IS 'PENDING, PAID, FAILED, or CANCELLED.';

COMMIT;
