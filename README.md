# Wiremit transfers

First version of Wiremit's USD transfer service. A customer sends between 10.00 and 1,000.00 USD to a recipient they have saved. Wiremit charges 3% of the amount, rounded half up to the nearest cent, with a minimum fee of 2.00 USD. The customer pays the amount plus the fee.

The repository is a PostgreSQL schema, a FastAPI service, and a single-page send-money screen served by that service. There is no frontend build step.

## Architecture

```
browser  -->  FastAPI (app/, static/)  -->  PostgreSQL 16
                 fee.py                      customers
                 transfers API               recipients
                                             transfers
```

- `db/schema.sql` owns the tables, keys, and checks. The API does not create tables.
- `db/seed.sql` loads sample customers, recipients, and transfers. Timestamps are relative to the moment the file runs, in `Africa/Harare`, so the reporting queries stay meaningful on any day.
- `app/fee.py` is the only fee calculation. Creating a transfer calls it and stores the result as `PENDING`.
- `static/` is the page at `/`. CSS and JavaScript are served from `/static`.
- JSON uses camelCase. Money is a string with two decimal places (`"52.00"`), never a float.

| Method | Path | Result |
|---|---|---|
| `GET` | `/health` | `{"status":"ok"}`, or 503 when the database cannot be reached |
| `POST` | `/transfers` | Validates the customer, the recipient, and the amount. Saves `PENDING`. 201, or 400 with a clear message |
| `GET` | `/transfers/{id}` | One transfer, or 404 |
| `PATCH` | `/transfers/{id}/cancel` | `PENDING` becomes `CANCELLED`. 409 when it is not pending |
| `GET` | `/customers/{id}/transfers` | That customer's transfers, newest first. Optional `?status=` |
| `GET` | `/customers` | Customers for the page dropdown |
| `GET` | `/customers/{id}/recipients` | That customer's saved recipients |

## Where I focused

I spent the extra time on data and on the web page. The API is complete and tested, because the page and the queries both sit on it, but those two areas are where I wanted the work to show.

**Data.** Amounts are `NUMERIC(10,2)`. A float cannot represent 0.10 exactly, and a remittance fee cannot be allowed to drift by a fraction of a cent. Checks in the database reject an amount outside 10.00–1000.00, a fee under 2.00, a total that is not `amount + fee`, and any status other than `PENDING`, `PAID`, `FAILED`, or `CANCELLED`. A recipient belongs to one customer. A second foreign key, `(recipient_id, customer_id)`, makes it impossible to save a transfer whose recipient belongs to someone else, even if the API forgot to check. Foreign keys are indexed, and `(status, created_at)` matches the pending-queue query: equality on status, then a range on time. The three queries in `db/queries.sql` are the operational questions: pending transfers older than one hour with both names, this calendar month's amount and fees per customer with the highest send first, and customers who have never sent a transfer. The month is a half-open range in `Africa/Harare`, so the first of the month is included and the first of next month is not.

**Web.** The page at `/` is one HTML file, one stylesheet, and one script. The customer dropdown comes from the API. Changing customer loads that person's recipients and their transfer history. The amount field previews the fee and total before submit, using integer cents so the preview matches the Python rounding, including the 2.00 minimum. `105.50` previews as fee `3.17` and total `108.67`. A rejected submit shows the API's 400 message unchanged. History has All, Pending, Paid, Failed, and Cancelled filters. A pending row can be cancelled, and the table refreshes from the server. Chipo Mutasa is the seeded customer with a recipient and no transfers, so the empty state is real data rather than a hidden branch.

## Start the service

Docker Desktop (or another engine with Compose v2) and nothing else:

```bash
docker compose up --build
```

Then open:

- Send money: http://localhost:8000/
- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health

Compose starts PostgreSQL 16, loads `db/schema.sql` and `db/seed.sql` through `/docker-entrypoint-initdb.d/`, and starts the API only after the database healthcheck can see a customer row. The sample login is user `wiremit`, password `wiremit`, database `wiremit`. Those values are local placeholders in `.env.example`. Copy that file to `.env` only if you want different ones. `.env` is gitignored.

The init scripts run when the data volume is first created. To apply a later edit to the schema or the seed:

```bash
docker compose down -v
docker compose up --build
```

`down -v` deletes the database volume.

## Tests

The API tests need PostgreSQL and a database whose name contains `test`. They load `db/schema.sql`, then roll each test back. With the Compose stack running, that database already exists as `wiremit_test` (empty; the suite creates the tables):

```bash
pip install -r requirements.txt
```

PowerShell:

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://wiremit:wiremit@localhost:5432/wiremit_test"
pytest
```

bash:

```bash
TEST_DATABASE_URL=postgresql+psycopg://wiremit:wiremit@localhost:5432/wiremit_test pytest
```

`tests/test_fee.py` checks the fee table from the brief (10.00, 50.00, 66.67, 100.00, and 1000.00) plus out-of-range amounts and the half-up case 105.50 → 3.17. `tests/test_api.py` covers health, creating a transfer, invalid input, a recipient that belongs to another customer, cancel, the status filter, and the page being served.

GitHub Actions (`.github/workflows/ci.yml`) does the same on every push: a PostgreSQL 16 service, `db/schema.sql`, `db/seed.sql`, then `pytest`.

## Reporting queries

With Compose up:

```bash
docker compose exec db psql -U wiremit -d wiremit -f /sql/queries.sql
```

That runs the three questions in `db/queries.sql`. The session time zone is `Africa/Harare`.

## Assumptions

- 10.00 and 1000.00 are allowed. 9.99 and 1000.01 are not.
- The percentage is rounded to cents first. The 2.00 minimum applies to that rounded fee. 66.67 × 3% is 2.0001, which rounds to 2.00. 105.50 × 3% is 3.165, which rounds half up to 3.17.
- The fee column in the seed is an illustration so the analytical queries have mixed fees. It is not the 3% rule. Rows created by `POST /transfers` use `app/fee.py`.
- A bad create (unknown customer, wrong recipient, amount out of range, malformed body) is 400. A missing transfer, or a customer id on the list endpoint, is 404. Cancel of a transfer that is not `PENDING` is 409.
- `?status=` must be `PENDING`, `PAID`, `FAILED`, or `CANCELLED`. Lowercase is rejected.
- The page is a staff-style screen for the sample customers. It does not authenticate the caller. That is acceptable for this version and would not be acceptable in production.
- "This month" in the reporting query follows the Africa/Harare calendar. The API stores `timestamptz` and does not itself aggregate by month.

## What I would do next

- Authenticate the caller and authorize each route so one customer cannot list or cancel another customer's transfers.
- A payout step that moves `PENDING` to `PAID` or `FAILED`, with an idempotency key so a retried create cannot charge twice.
- Alembic migrations, so schema changes are applied to a database that already has data. `schema.sql` remains the readable definition.
- Pagination on the transfer list, and a scheduled read of the pending-older-than-one-hour query for operations.
- Build and publish the Docker image from CI, and run the three reporting queries there as a smoke check that the seed still satisfies them.
