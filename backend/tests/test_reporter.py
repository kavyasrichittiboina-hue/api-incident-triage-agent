"""Offline tests for the report stage (no network, no API key)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx

from app.agent.gemini_client import GeminiClient
from app.agent.reporter import (
    BugReportDraft,
    EvidenceItem,
    build_report,
    compute_report_hash,
    render_issue_markdown,
)

URL = "https://api.example.com/api/users"

NARRATIVE: dict[str, Any] = {
    "summary": "POST /api/users fails with an undocumented 500.",
    "reproduction_steps": ["Send POST /api/users with a valid body."],
    "expected_behavior": "201 Created",
    "actual_behavior": "500 Internal Server Error",
    "next_steps": ["Check server logs."],
    "hypotheses": [{"statement": "Duplicate email is unhandled", "confidence": "medium"}],
    "verified_findings": [{"statement": "FAKE FINDING", "evidence_ids": ["zzz"]}],
}


def _items() -> list[EvidenceItem]:
    probe = {
        "outcome": "response",
        "method": "POST",
        "url": URL,
        "status_code": 500,
        "duration_ms": 120,
        "body_text": '{"error": "internal_error"}',
    }
    diff = {
        "method": "POST",
        "endpoint_url": URL,
        "status_code": 500,
        "findings": [
            {
                "kind": "undocumented_status",
                "detail": "Status 500 is not documented (documented: 201, 422).",
                "path": "$",
            }
        ],
    }
    return [
        EvidenceItem("p1", "HTTP_PROBE", "http_probe", probe),
        EvidenceItem("s1", "SCHEMA_DIFF", "contract_comparison", diff),
    ]


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> GeminiClient:
    return GeminiClient(
        api_key="k",
        model="m",
        transport=httpx.MockTransport(handler),
        backoff_seconds=0.0,
    )


def _ok(request: httpx.Request) -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps(NARRATIVE)}]}}]}
    return httpx.Response(200, json=body)


def _report(handler: Callable[[httpx.Request], httpx.Response] = _ok) -> BugReportDraft:
    return asyncio.run(
        build_report(_client(handler), user_prompt="users endpoint fails", items=_items())
    )


def test_verified_findings_come_from_evidence_not_from_the_model() -> None:
    report = _report()
    statements = [f.statement for f in report.verified_findings]
    assert not any("FAKE" in s for s in statements)
    assert len(statements) == 2
    assert {i for f in report.verified_findings for i in f.evidence_ids} == {"p1", "s1"}


def test_hypotheses_are_kept_separate_and_confidence_is_normalised() -> None:
    report = _report()
    assert [h.confidence for h in report.hypotheses] == ["MEDIUM"]
    assert report.used_fallback is False


def test_severity_is_high_for_a_5xx() -> None:
    assert _report().severity == "HIGH"


def test_gemini_outage_still_produces_a_report() -> None:
    report = _report(lambda request: httpx.Response(503))
    assert report.used_fallback is True
    assert report.verified_findings
    assert report.hypotheses == []
    assert report.severity == "HIGH"


def test_report_hash_is_stable_and_changes_with_content() -> None:
    report = _report()
    assert compute_report_hash(report) == compute_report_hash(_report())
    changed = report.model_copy(update={"summary": "something else"})
    assert compute_report_hash(changed) != compute_report_hash(report)


def test_issue_markdown_separates_verified_from_hypotheses() -> None:
    markdown = render_issue_markdown(_report())
    assert "Verified findings (observed by tools)" in markdown
    assert "AI hypotheses (unverified)" in markdown
    assert "FAKE" not in markdown


def test_fallback_reproduction_steps_preserve_query_parameters() -> None:
    probe = {
        "outcome": "response",
        "method": "GET",
        "final_url": "https://petstore3.swagger.io/api/v3/pet/findByStatus?status=available",
        "status_code": 500,
    }
    report = asyncio.run(
        build_report(
            _client(lambda request: httpx.Response(503)),
            user_prompt="Check GET /pet/findByStatus",
            items=[EvidenceItem("p1", "HTTP_PROBE", "http_probe", probe)],
        )
    )
    assert any("?status=available" in step for step in report.reproduction_steps)
