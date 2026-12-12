"""The report's Actual text must come from evidence, not from the model or the prompt."""

from __future__ import annotations

import asyncio
import json

import httpx

from app.agent.gemini_client import GeminiClient
from app.agent.reporter import EvidenceItem, build_report

CLAIM = {
    "summary": "POST /api/users returns HTTP 500.",
    "reproduction_steps": ["Send POST /api/users."],
    "expected_behavior": "201 Created",
    "actual_behavior": "POST /api/users returned HTTP 500",
    "next_steps": ["Check logs."],
    "hypotheses": [],
}


def _client() -> GeminiClient:
    def handler(request: httpx.Request) -> httpx.Response:
        text = json.dumps(CLAIM)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    return GeminiClient(
        api_key="k", model="m", transport=httpx.MockTransport(handler), backoff_seconds=0.0
    )


def test_actual_behavior_comes_from_evidence_not_the_model() -> None:
    probe = {"outcome": "connect_error", "method": "POST", "url": "http://x/api/users"}
    items = [EvidenceItem("p1", "HTTP_PROBE", "http_probe", probe)]
    report = asyncio.run(
        build_report(_client(), user_prompt="POST /api/users returns 500", items=items)
    )
    assert "500" not in report.actual_behavior
    assert "connect_error" in report.actual_behavior
