"""The planner must always probe the endpoint named in the request."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from app.agent.gemini_client import GeminiClient
from app.agent.planner import InvestigationPlan, plan_investigation

PROMPT = "Investigate why POST /api/users returns HTTP 500 for valid data."
GET_ONLY = {"steps": [{"tool": "probe", "method": "GET", "path": "/api/users", "purpose": "x"}]}


def _client(reply: dict[str, Any]) -> GeminiClient:
    def handler(request: httpx.Request) -> httpx.Response:
        text = json.dumps(reply)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    return GeminiClient(
        api_key="k", model="m", transport=httpx.MockTransport(handler), backoff_seconds=0.0
    )


def _plan(
    reply: dict[str, Any], methods: frozenset[str], has_spec: bool = True
) -> InvestigationPlan:
    return asyncio.run(
        plan_investigation(
            _client(reply),
            user_prompt=PROMPT,
            target_base_url="https://api.example.com",
            has_spec=has_spec,
            allowed_methods=methods,
        )
    )


def test_named_post_endpoint_is_added_first_when_model_omits_it() -> None:
    plan = _plan(GET_ONLY, frozenset({"GET", "HEAD", "POST"}))
    first = plan.steps[0]
    assert (first.tool, first.method, first.path) == ("probe", "POST", "/api/users")
    assert any(s.tool == "inspect_spec" and s.method == "POST" for s in plan.steps)


def test_no_post_step_when_post_is_not_allowed() -> None:
    plan = _plan(GET_ONLY, frozenset({"GET", "HEAD"}))
    assert all(s.method != "POST" for s in plan.steps)


def test_existing_post_probe_is_not_duplicated() -> None:
    reply = {"steps": [{"tool": "probe", "method": "POST", "path": "/api/users", "purpose": "x"}]}
    plan = _plan(reply, frozenset({"GET", "HEAD", "POST"}), has_spec=False)
    assert [(s.tool, s.method) for s in plan.steps] == [("probe", "POST")]
