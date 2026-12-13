"""Offline executor tests: in-memory SQLite plus fake probe and inspector tools."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models.investigation  # noqa: F401
from app.agent.executor import InvestigationExecutor
from app.agent.planner import InvestigationPlan, PlanStep
from app.db.base import Base
from app.models.enums import EvidenceType, InvestigationStatus, StepStatus
from app.repositories.investigation_repository import InvestigationRepository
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
                        "content": {
                            "application/json": {"schema": {"type": "object", "required": ["id"]}}
                        },
                    }
                }
            }
        }
    },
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
        self.requests: list[Any] = []

    async def run(self, request: Any) -> FakeProbeResult:
        self.requests.append(request)
        result = self.responses.get(request.url)
        if result is None:
            raise RuntimeError("simulated tool crash")
        return result


class FakeInspector:
    def __init__(self) -> None:
        self.calls = 0

    async def inspect(self, *, spec_url: str, method: str, endpoint_url: str) -> OpenApiInspection:
        self.calls += 1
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


def _setup(
    repo: InvestigationRepository,
    responses: dict[str, FakeProbeResult],
    *,
    spec_url: str | None = SPEC_URL,
    max_probes: int = 20,
) -> tuple[InvestigationExecutor, FakeProbe, FakeInspector, Any]:
    inv = repo.create_investigation(
        access_token_hash="x" * 64,
        user_prompt="items endpoint fails",
        target_url=TARGET,
        openapi_spec_url=spec_url,
    )
    probe = FakeProbe(responses)
    inspector = FakeInspector()
    executor = InvestigationExecutor(
        repo=repo,
        investigation_id=inv.id,
        probe=probe,  # type: ignore[arg-type]
        inspector=inspector,  # type: ignore[arg-type]
        max_probes=max_probes,
    )
    return executor, probe, inspector, inv.id


def _plan(*paths: str) -> InvestigationPlan:
    return InvestigationPlan(steps=[PlanStep(tool="probe", method="GET", path=p) for p in paths])


def _run(executor: InvestigationExecutor, plan: InvestigationPlan) -> Any:
    return asyncio.run(executor.execute(plan))


def _evidence_types(repo: InvestigationRepository, inv_id: Any) -> list[EvidenceType]:
    inv = repo.get_by_id(inv_id)
    assert inv is not None
    return sorted(e.evidence_type for e in inv.evidence_items)


def test_undocumented_500_is_recorded_as_a_finding(repo: InvestigationRepository) -> None:
    responses = {f"{TARGET}/api/items": FakeProbeResult(OUTCOME_RESPONSE, 500, '{"error": "x"}')}
    executor, _, _, inv_id = _setup(repo, responses)
    summary = _run(executor, _plan("/api/items"))
    assert summary.final_status == InvestigationStatus.ANALYZING
    assert summary.findings == 1
    assert _evidence_types(repo, inv_id) == sorted(
        [EvidenceType.HTTP_PROBE, EvidenceType.OPENAPI_CONTRACT, EvidenceType.SCHEMA_DIFF]
    )
    steps = repo.list_steps(inv_id)
    assert [s.status for s in steps] == [StepStatus.COMPLETED, StepStatus.COMPLETED]


def test_crashing_probe_does_not_stop_the_run(repo: InvestigationRepository) -> None:
    responses = {f"{TARGET}/ok": FakeProbeResult(OUTCOME_RESPONSE, 200, "{}")}
    executor, _, _, inv_id = _setup(repo, responses, spec_url=None)
    summary = _run(executor, _plan("/crash", "/ok"))
    assert summary.steps_failed == 1
    assert summary.final_status == InvestigationStatus.ANALYZING
    statuses = [s.status for s in repo.list_steps(inv_id)]
    assert statuses == [StepStatus.FAILED, StepStatus.COMPLETED]


def test_probe_limit_skips_extra_steps(repo: InvestigationRepository) -> None:
    responses = {
        f"{TARGET}/a": FakeProbeResult(OUTCOME_RESPONSE, 200, "{}"),
        f"{TARGET}/b": FakeProbeResult(OUTCOME_RESPONSE, 200, "{}"),
    }
    executor, probe, _, inv_id = _setup(repo, responses, spec_url=None, max_probes=1)
    _run(executor, _plan("/a", "/b"))
    assert len(probe.requests) == 1
    assert [s.status for s in repo.list_steps(inv_id)] == [StepStatus.COMPLETED, StepStatus.SKIPPED]


def test_absolute_url_path_is_rejected_by_executor(repo: InvestigationRepository) -> None:
    executor, probe, _, inv_id = _setup(repo, {}, spec_url=None)
    evil = PlanStep.model_construct(tool="probe", method="GET", path="https://evil.example.com/x")
    _run(executor, InvestigationPlan(steps=[evil]))
    assert probe.requests == []
    assert repo.list_steps(inv_id)[0].status == StepStatus.FAILED


def test_without_spec_no_inspector_calls_and_only_probe_evidence(
    repo: InvestigationRepository,
) -> None:
    responses = {f"{TARGET}/a": FakeProbeResult(OUTCOME_RESPONSE, 200, "{}")}
    executor, _, inspector, inv_id = _setup(repo, responses, spec_url=None)
    _run(executor, _plan("/a"))
    assert inspector.calls == 0
    assert _evidence_types(repo, inv_id) == [EvidenceType.HTTP_PROBE]


def test_request_url_is_target_plus_path(repo: InvestigationRepository) -> None:
    responses = {f"{TARGET}/api/items": FakeProbeResult(OUTCOME_RESPONSE, 200, '{"id": 1}')}
    executor, probe, _, _ = _setup(repo, responses)
    _run(executor, _plan("/api/items"))
    assert probe.requests[0].url == f"{TARGET}/api/items"
    assert probe.requests[0].requested_by_llm is True


def test_probe_sends_query_params_and_defaults_from_openapi_contract(
    repo: InvestigationRepository,
) -> None:
    pet_spec: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {"title": "Petstore", "version": "1.0"},
        "servers": [{"url": "/api/v3"}],
        "paths": {
            "/pet/findByStatus": {
                "get": {
                    "parameters": [
                        {
                            "name": "status",
                            "in": "query",
                            "required": True,
                            "schema": {
                                "type": "string",
                                "default": "available",
                                "enum": ["available", "pending", "sold"],
                            },
                        }
                    ],
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }

    class PetInspector:
        async def inspect(
            self,
            *,
            spec_url: str,
            method: str,
            endpoint_url: str,
            target_base_url: str | None = None,
        ) -> OpenApiInspection:
            return inspect_spec(
                pet_spec,
                spec_url=spec_url,
                method=method,
                request_path=urlsplit(endpoint_url).path or "/",
                target_base_url=target_base_url,
            )

    inv = repo.create_investigation(
        access_token_hash="x" * 64,
        user_prompt="Check GET /pet/findByStatus",
        target_url=f"{TARGET}/api/v3",
        openapi_spec_url=f"{TARGET}/api/v3/openapi.json",
    )
    expected_url = f"{TARGET}/api/v3/pet/findByStatus?status=available"
    probe = FakeProbe({expected_url: FakeProbeResult(OUTCOME_RESPONSE, 200, "[]")})
    executor = InvestigationExecutor(
        repo=repo,
        investigation_id=inv.id,
        probe=probe,  # type: ignore[arg-type]
        inspector=PetInspector(),  # type: ignore[arg-type]
    )
    plan = InvestigationPlan(
        steps=[
            PlanStep(tool="inspect_spec", method="GET", path="/pet/findByStatus"),
            PlanStep(tool="probe", method="GET", path="/pet/findByStatus"),
        ]
    )
    summary = _run(executor, plan)
    assert summary.steps_failed == 0
    assert probe.requests[0].url == expected_url
    steps = repo.list_steps(inv.id)
    assert any("?status=available" in s.progress_message for s in steps)
