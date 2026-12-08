-- Empty database for pytest. The suite applies db/schema.sql itself and
-- refuses any database whose name does not contain "test".
-- \gexec runs the SELECT result, and only when that database is missing,
-- so this file is safe when POSTGRES_DB is already wiremit_test.
SELECT 'CREATE DATABASE wiremit_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'wiremit_test')\gexec
