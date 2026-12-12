"""Expected responses must not be reported as defects."""

from __future__ import annotations

import asyncio
from typing import Any

from app.agent.gemini_client import GeminiError
from app.agent.reporter import EvidenceItem, build_report, derive_verified_findings

URL = "http://127.0.0.1:9000/api/users"


def _probe(status: int | None, outcome: str = "response", method: str = "GET") -> EvidenceItem:
    return EvidenceItem(
        id="e1",
        evidence_type="HTTP_PROBE",
        source_tool="http_probe",
        data={"method": method, "final_url": URL, "outcome": outcome, "status_code": status},
    )


class FailingClient:
    async def generate_json(self, *, system: str, prompt: str) -> dict[str, Any]:
        raise GeminiError("boom")


def _report(items: list[EvidenceItem]) -> Any:
    return asyncio.run(build_report(FailingClient(), user_prompt="x", items=items))  # type: ignore[arg-type]


def test_405_is_an_observation_not_a_defect() -> None:
    findings = derive_verified_findings([_probe(405)])
    assert [f.kind for f in findings] == ["observation"]
    assert URL in findings[0].statement
    report = _report([_probe(405)])
    assert report.defect_detected is False
    assert report.title.startswith("No defect verified")


def test_500_is_a_defect() -> None:
    report = _report([_probe(500, method="POST")])
    assert report.defect_detected is True
    assert report.verified_findings[0].kind == "defect"
    assert report.title.startswith("POST")


def test_blocked_request_is_an_observation() -> None:
    findings = derive_verified_findings([_probe(None, outcome="blocked")])
    assert [f.kind for f in findings] == ["observation"]


def test_connection_failure_is_still_a_defect() -> None:
    findings = derive_verified_findings([_probe(None, outcome="connect_error")])
    assert [f.kind for f in findings] == ["defect"]


def test_contract_mismatch_is_a_defect_and_sorts_before_observations() -> None:
    diff = EvidenceItem(
        id="e2",
        evidence_type="SCHEMA_DIFF",
        source_tool="contract_comparison",
        data={
            "method": "GET",
            "endpoint_url": URL,
            "findings": [{"kind": "missing_required_field", "detail": "'currency' is missing"}],
        },
    )
    findings = derive_verified_findings([_probe(405), diff])
    assert [f.kind for f in findings] == ["defect", "observation"]
