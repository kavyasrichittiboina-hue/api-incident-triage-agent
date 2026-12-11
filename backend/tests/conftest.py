"""Shared Pytest fixtures for Milestone 2 backend tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import Settings
from app.db.base import Base


@pytest.fixture()
def test_settings() -> Settings:
    """Return an isolated Settings object configured for test mode."""
    return Settings(
        APP_ENV="test",
        APP_DEBUG=False,
        LOG_LEVEL="INFO",
        DATABASE_URL=SecretStr("sqlite+pysqlite:///:memory:"),
    )


@pytest.fixture()
def db_engine() -> Generator[Engine, None, None]:
    """Create an in-memory SQLite engine with foreign key enforcement enabled."""
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a clean SQLAlchemy Session per test."""
    factory = sessionmaker(
        bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    session = factory()
    try:
        yield session
    finally:
        session.close()
