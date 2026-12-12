"""An unauthorized POST request ends the investigation clearly, sending nothing."""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy.orm import Session

from app.models.enums import InvestigationStatus
from app.repositories.investigation_repository import InvestigationRepository
from app.security.access_control import generate_capability_token, hash_capability_token
from app.services.pipeline import run_investigation


class NoCallGemini:
    async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        raise AssertionError("Gemini must not be called when the request is blocked.")


def test_unauthorized_post_fails_with_a_clear_reason(db_session: Session) -> None:
    repo = InvestigationRepository(db_session)
    inv = repo.create_investigation(
        access_token_hash=hash_capability_token(generate_capability_token()),
        user_prompt="Use POST /api/users, avoid GET and HEAD, and record the response.",
        target_url="https://api.example.com",
    )
    inv_id = inv.id
    db_session.commit()

    status = asyncio.run(
        run_investigation(
            repo=repo,
            investigation_id=inv_id,
            gemini=NoCallGemini(),  # type: ignore[arg-type]
            probe=None,  # type: ignore[arg-type]
            inspector=None,  # type: ignore[arg-type]
        )
    )

    assert status == InvestigationStatus.FAILED
    latest = repo.get_by_id(inv_id)
    assert latest is not None
    assert latest.status == InvestigationStatus.FAILED
    assert "POST /api/users" in (latest.failure_reason or "")
    assert "not authorized" in (latest.failure_reason or "")
    assert list(latest.evidence_items) == []
    assert list(latest.bug_reports) == []
