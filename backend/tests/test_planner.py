"""Offline tests for the Gemini client and planner (no network, no API key)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.agent.gemini_client import GeminiClient, GeminiError
from app.agent.planner import InvestigationPlan, plan_investigation


def _reply(obj: Any) -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]}
    return httpx.Response(200, json=body)


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> GeminiClient:
    return GeminiClient(
        api_key="test-key",
        model="gemini-test",
        transport=httpx.MockTransport(handler),
        backoff_seconds=0.0,
    )


def _plan(client: GeminiClient, has_spec: bool = True) -> InvestigationPlan:
    return asyncio.run(
        plan_investigation(
            client,
            user_prompt="Investigate why the users endpoint returns errors",
            target_base_url="https://api.example.com",
            has_spec=has_spec,
        )
    )


def test_valid_plan_is_accepted() -> None:
    steps = [
        {"tool": "probe", "method": "GET", "path": "/api/users", "purpose": "baseline"},
        {"tool": "inspect_spec", "method": "GET", "path": "/api/users", "purpose": "contract"},
    ]
    plan = _plan(_client(lambda request: _reply({"steps": steps})))
    assert plan.used_fallback is False
    assert [s.tool for s in plan.steps] == ["probe", "inspect_spec"]


def test_absolute_url_and_disallowed_method_steps_are_dropped() -> None:
    steps = [
        {"tool": "probe", "method": "GET", "path": "https://evil.example.com/x", "purpose": "x"},
        {"tool": "probe", "method": "DELETE", "path": "/api/users", "purpose": "x"},
        {"tool": "probe", "method": "GET", "path": "//evil.example.com", "purpose": "x"},
        {"tool": "probe", "method": "get", "path": "/api/healthy", "purpose": "ok"},
    ]
    plan = _plan(_client(lambda request: _reply({"steps": steps})))
    assert [s.path for s in plan.steps] == ["/api/healthy"]
    assert plan.steps[0].method == "GET"


def test_spec_step_dropped_when_no_spec() -> None:
    steps = [{"tool": "inspect_spec", "method": "GET", "path": "/a", "purpose": "x"}]
    plan = _plan(_client(lambda request: _reply({"steps": steps})), has_spec=False)
    assert plan.used_fallback is True
    assert all(s.tool == "probe" for s in plan.steps)


def test_gemini_outage_falls_back() -> None:
    plan = _plan(_client(lambda request: httpx.Response(503)))
    assert plan.used_fallback is True
    assert plan.steps


def test_garbage_output_falls_back() -> None:
    plan = _plan(_client(lambda request: _reply({"unexpected": True})))
    assert plan.used_fallback is True


def test_retry_then_success() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429)
        return _reply({"steps": [{"tool": "probe", "path": "/ok", "purpose": "p"}]})

    plan = _plan(_client(handler))
    assert calls["n"] == 2
    assert plan.used_fallback is False


def test_api_key_is_in_header_not_url() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["header"] = request.headers.get("x-goog-api-key")
        return _reply({"steps": []})

    _plan(_client(handler))
    assert "test-key" not in seen["url"]
    assert seen["header"] == "test-key"


def test_non_retryable_error_raises_from_client() -> None:
    client = _client(lambda request: httpx.Response(400))
    with pytest.raises(GeminiError):
        asyncio.run(client.generate_json(system="s", prompt="p"))


def test_thinking_part_is_skipped_in_gemini_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": "Let me think..."},
                            {"text": json.dumps({"steps": [{"tool": "probe", "path": "/ok"}]})},
                        ]
                    }
                }
            ]
        }
        return httpx.Response(200, json=body)

    plan = _plan(_client(handler))
    assert plan.used_fallback is False
    assert [(s.tool, s.method, s.path) for s in plan.steps] == [("probe", "GET", "/ok")]
