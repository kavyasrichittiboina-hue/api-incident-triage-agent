"""Offline pipeline tests: SQLite, fake tools, mocked Gemini."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models.investigation  # noqa: F401
from app.agent.gemini_client import GeminiClient
from app.db.base import Base
from app.models.enums import InvestigationStatus
from app.repositories.investigation_repository import InvestigationRepository
from app.services.pipeline import run_investigation
from app.tools.http_probe import OUTCOME_RESPONSE
from app.tools.openapi_inspector import OpenApiInspection, inspect_spec

TARGET = "https://api.example.com"
SPEC_URL = "https://api.example.com/openapi.json"
SPEC: dict[str, Any] = {
    "openapi": "3.0.0",
    "info": {"title": "T", "version": "1"},
    "paths": {
        "/api/items": {
            "get": {
                "responses": {
                    "200": {
                        "description": "ok",
                        "content": {"application/json": {"schema": {"type": "object"}}},
                    }
                }
            }
        }
    },
}

REPLY: dict[str, Any] = {
    "steps": [
        {"tool": "probe", "method": "GET", "path": "/api/items", "purpose": "p"},
        {"tool": "inspect_spec", "method": "GET", "path": "/api/items", "purpose": "c"},
    ],
    "summary": "Items endpoint fails.",
    "reproduction_steps": ["GET /api/items"],
    "expected_behavior": "200",
    "actual_behavior": "500",
    "next_steps": ["Check logs"],
    "hypotheses": [{"statement": "Unhandled error", "confidence": "LOW"}],
}


@dataclass
class FakeProbeResult:
    outcome: str
    status_code: int | None
    body_text: str | None = None
    body_truncated: bool = False
    error: str | None = None


class FakeProbe:
    def __init__(self, responses: dict[str, FakeProbeResult]) -> None:
        self.responses = responses

    async def run(self, request: Any) -> FakeProbeResult:
        result = self.responses.get(request.url)
        if result is None:
            raise RuntimeError("simulated tool crash")
        return result


class FakeInspector:
    async def inspect(self, *, spec_url: str, method: str, endpoint_url: str) -> OpenApiInspection:
        return inspect_spec(
            SPEC,
            spec_url=spec_url,
            method=method,
            request_path=urlsplit(endpoint_url).path or "/",
        )


@pytest.fixture
def repo() -> Iterator[InvestigationRepository]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield InvestigationRepository(session)


def _gemini(handler: Any) -> GeminiClient:
    return GeminiClient(
        api_key="k",
        model="m",
        transport=httpx.MockTransport(handler),
        backoff_seconds=0.0,
    )


def _ok(request: httpx.Request) -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps(REPLY)}]}}]}
    return httpx.Response(200, json=body)


def _run(
    repo: InvestigationRepository, gemini: GeminiClient, responses: dict[str, FakeProbeResult]
) -> tuple[InvestigationStatus, Any]:
    inv = repo.create_investigation(
        access_token_hash="x" * 64,
        user_prompt="items endpoint fails",
        target_url=TARGET,
        openapi_spec_url=SPEC_URL,
    )
    repo.session.commit()
    status = asyncio.run(
        run_investigation(
            repo=repo,
            investigation_id=inv.id,
            gemini=gemini,
            probe=FakeProbe(responses),  # type: ignore[arg-type]
            inspector=FakeInspector(),  # type: ignore[arg-type]
        )
    )
    return status, inv.id


def test_happy_path_ends_awaiting_approval_with_hashed_report(
    repo: InvestigationRepository,
) -> None:
    responses = {f"{TARGET}/api/items": FakeProbeResult(OUTCOME_RESPONSE, 500, '{"e": 1}')}
    status, inv_id = _run(repo, _gemini(_ok), responses)
    assert status == InvestigationStatus.AWAITING_APPROVAL
    inv = repo.get_by_id(inv_id)
    assert inv is not None
    assert inv.status == InvestigationStatus.AWAITING_APPROVAL
    assert len(inv.bug_reports) == 1
    report = inv.bug_reports[0]
    assert len(report.report_hash) == 64
    assert report.verified_findings
    assert inv.lifecycle_metadata["plan"]["used_fallback"] is False
    assert inv.lifecycle_metadata["report"]["severity"] == "HIGH"


def test_gemini_outage_still_reaches_approval(repo: InvestigationRepository) -> None:
    responses = {f"{TARGET}/": FakeProbeResult(OUTCOME_RESPONSE, 200, "{}")}
    status, inv_id = _run(repo, _gemini(lambda request: httpx.Response(503)), responses)
    assert status == InvestigationStatus.AWAITING_APPROVAL
    inv = repo.get_by_id(inv_id)
    assert inv is not None
    assert inv.lifecycle_metadata["plan"]["used_fallback"] is True
    assert inv.lifecycle_metadata["report"]["used_fallback"] is True
