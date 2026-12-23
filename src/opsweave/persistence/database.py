"""Database engine and session management (SQLite default, PostgreSQL ready)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from opsweave.persistence.models import Base


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine with safe defaults for SQLite and PostgreSQL."""
    if database_url.startswith("sqlite:///"):
        raw_path = database_url.removeprefix("sqlite:///")
        if raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )
    return create_engine(database_url, pool_pre_ping=True, future=True)


def init_schema(engine: Engine) -> None:
    """Create tables idempotently for local dev/tests (use Alembic in production)."""
    Base.metadata.create_all(bind=engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a typed sessionmaker bound to ``engine``."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def session_scope(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a transactional database session."""
    session = factory()
    try:
        yield session
    finally:
        session.close()
