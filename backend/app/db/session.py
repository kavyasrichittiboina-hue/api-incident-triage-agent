"""SQLAlchemy engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def build_engine(settings: Settings | None = None) -> Engine:
    """Create a configured SQLAlchemy Engine from Settings."""
    resolved = settings or get_settings()
    database_url = resolved.DATABASE_URL.get_secret_value()

    engine_kwargs: dict[str, Any] = {
        "echo": resolved.DB_ECHO,
        "pool_pre_ping": True,
    }
    if not database_url.startswith("sqlite"):
        engine_kwargs["pool_size"] = resolved.DB_POOL_SIZE
        engine_kwargs["max_overflow"] = resolved.DB_MAX_OVERFLOW

    return create_engine(database_url, **engine_kwargs)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured sessionmaker bound to `engine`."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy Session and guarantee closure."""
    engine = build_engine()
    session_factory = create_session_factory(engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
