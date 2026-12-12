"""Shared API dependencies."""

from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy.orm import Session, sessionmaker

from app.db.session import build_engine, create_session_factory


@lru_cache(maxsize=1)
def session_factory() -> sessionmaker[Session]:
    """One engine for requests, background tasks and SSE polling."""
    return create_session_factory(build_engine())


def get_session() -> Generator[Session, None, None]:
    """Request-scoped session from the shared engine."""
    with session_factory()() as session:
        yield session
