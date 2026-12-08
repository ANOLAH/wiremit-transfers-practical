"""PostgreSQL for the API tests.

Each test runs inside a transaction that is rolled back, so rows never
leak into the next test. The database name must contain ``test`` so a
mistake cannot wipe the development database.
"""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db import normalize_database_url

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "db" / "schema.sql"


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        pytest.fail(
            "Set TEST_DATABASE_URL to a PostgreSQL database whose name contains 'test'."
        )
    url = normalize_database_url(url)
    name = url.rsplit("/", 1)[-1].split("?", 1)[0]
    if "test" not in name:
        pytest.fail(
            f"Refusing to run API tests against database {name!r}. "
            "Use a database whose name contains 'test'."
        )
    return url


def _sql_statements(script: str) -> list[str]:
    """Split db/schema.sql into statements.

    Line comments are removed first. The script's BEGIN and COMMIT are
    skipped because each statement is executed on its own.
    """
    lines: list[str] = []
    for line in script.splitlines():
        code = line.split("--", 1)[0]
        if code.strip():
            lines.append(code)
    statements: list[str] = []
    for chunk in "\n".join(lines).split(";"):
        statement = chunk.strip()
        if statement and statement.upper() not in {"BEGIN", "COMMIT"}:
            statements.append(statement)
    return statements


def _apply_schema(engine: Engine) -> None:
    script = SCHEMA.read_text(encoding="utf-8")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(
            "DROP TABLE IF EXISTS transfers, recipients, customers CASCADE"
        )
        for statement in _sql_statements(script):
            conn.exec_driver_sql(statement)


@pytest.fixture(scope="session")
def engine() -> Generator[Engine, None, None]:
    db_engine = create_engine(_test_database_url(), pool_pre_ping=True)
    _apply_schema(db_engine)
    yield db_engine
    db_engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Generator[Session, None, None]:
    """A session whose commit is a savepoint. The outer transaction rolls back."""
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield db
    finally:
        db.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
