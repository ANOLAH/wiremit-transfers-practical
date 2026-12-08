"""PostgreSQL connection for the API.

The process environment supplies the location. Nothing in this module
opens a socket at import time, so tests can import the app without a
database and point a request at a different engine.

DATABASE_URL examples:
  postgresql+psycopg://wiremit:wiremit@localhost:5432/wiremit
  postgresql://wiremit:wiremit@localhost:5432/wiremit
"""

import os
from collections.abc import Generator

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

_engine: Engine | None = None


def normalize_database_url(url: str) -> str:
    """Use the psycopg v3 driver when the URL does not name one.

    ``postgres://`` is the older scheme some hosts still emit.
    ``postgresql://`` would make SQLAlchemy pick psycopg2, which this
    project does not install.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Example: "
            "postgresql+psycopg://wiremit:wiremit@localhost:5432/wiremit"
        )
    return normalize_database_url(url)


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        # pool_pre_ping drops a connection that died between requests
        # before the route tries to use it.
        _engine = create_engine(database_url(), pool_pre_ping=True)
    return _engine


def get_db() -> Generator[Session, None, None]:
    """One database session for one request."""
    try:
        engine = get_engine()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    session = Session(engine, expire_on_commit=False)
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
