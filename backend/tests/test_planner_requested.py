"""The agent must follow the method and endpoint the user named."""

from __future__ import annotations

import asyncio
from typing import Any

from app.agent.gemini_client import GeminiError
from app.agent.planner import (
    InvestigationPlan,
    excluded_methods,
    parse_requested_step,
    plan_investigation,
)

PROMPT = "Use POST /api/users, avoid GET and HEAD, and record the actual response."
ALL = frozenset({"GET", "HEAD", "POST"})


class FakeClient:
    def __init__(self, data: dict[str, Any] | None = None, *, fail: bool = False) -> None:
        self.data = data or {}
        self.fail = fail
        self.calls = 0

    async def generate_json(self, *, system: str, prompt: str) -> dict[str, Any]:
        self.calls += 1
        if self.fail:
            raise GeminiError("boom")
        return self.data


def _plan(
    client: FakeClient,
    prompt: str,
    methods: frozenset[str] = ALL,
    has_spec: bool = True,
) -> InvestigationPlan:
    return asyncio.run(
        plan_investigation(
            client,  # type: ignore[arg-type]
            user_prompt=prompt,
            target_base_url="http://target.example",
            has_spec=has_spec,
            allowed_methods=methods,
        )
    )


def _probes(plan: InvestigationPlan) -> list[tuple[str, str]]:
    return [(s.method, s.path) for s in plan.steps if s.tool == "probe"]


def test_parse_handles_case_and_connecting_words() -> None:
    assert parse_requested_step("why does post to /api/users fail") == ("POST", "/api/users")
    assert parse_requested_step("GET /api/orders/7.") == ("GET", "/api/orders/7")


def test_parse_skips_negated_mentions() -> None:
    prompt = "Do not use GET /api/users. Use POST /api/users."
    assert parse_requested_step(prompt) == ("POST", "/api/users")


def test_parse_returns_none_without_an_endpoint() -> None:
    assert parse_requested_step("Checkout is broken") is None


def test_excluded_methods() -> None:
    assert excluded_methods(PROMPT) == frozenset({"GET", "HEAD"})
    assert excluded_methods("Investigate POST /api/users") == frozenset()


def test_unauthorized_post_is_blocked_not_replaced_by_get() -> None:
    client = FakeClient({"steps": [{"tool": "probe", "method": "GET", "path": "/api/users"}]})
    plan = _plan(client, PROMPT, methods=frozenset({"GET", "HEAD"}))
    assert plan.steps == []
    assert plan.blocked_reason is not None
    assert "POST /api/users" in plan.blocked_reason
    assert "not authorized" in plan.blocked_reason
    assert client.calls == 0


def test_requested_post_is_planned_and_model_guesses_are_dropped() -> None:
    client = FakeClient(
        {
            "steps": [
                {"tool": "probe", "method": "POST", "path": "/"},
                {"tool": "probe", "method": "GET", "path": "/api/users"},
            ]
        }
    )
    plan = _plan(client, PROMPT)
    assert _probes(plan) == [("POST", "/api/users")]
    assert plan.used_fallback is False
    assert plan.blocked_reason is None
    assert any("Dropped POST /" in note for note in plan.notes)


def test_model_failure_falls_back_to_the_requested_method_not_get() -> None:
    plan = _plan(FakeClient(fail=True), PROMPT)
    assert plan.used_fallback is True
    assert _probes(plan) == [("POST", "/api/users")]
    assert [s.tool for s in plan.steps] == ["probe", "inspect_spec"]


def test_fallback_without_explicit_endpoint_is_unchanged() -> None:
    plan = _plan(FakeClient(fail=True), "Checkout is broken", methods=frozenset({"GET", "HEAD"}))
    assert plan.used_fallback is True
    assert _probes(plan) == [("GET", "/")]


def test_mutating_probe_without_a_named_endpoint_is_dropped() -> None:
    client = FakeClient({"steps": [{"tool": "probe", "method": "POST", "path": "/admin"}]})
    plan = _plan(client, "Checkout is broken")
    assert plan.steps == []
    assert plan.blocked_reason is not None


def test_query_parameters_are_preserved_from_prompt_and_step_dict() -> None:
    assert parse_requested_step("Check GET /pet/findByStatus?status=available.") == (
        "GET",
        "/pet/findByStatus?status=available",
    )
    client = FakeClient(
        {
            "steps": [
                {
                    "tool": "inspect_spec",
                    "method": "GET",
                    "path": "/pet/findByStatus",
                    "purpose": "contract",
                },
                {
                    "tool": "probe",
                    "method": "GET",
                    "path": "/pet/findByStatus",
                    "query_params": {"status": "available"},
                    "purpose": "probe with status",
                },
            ]
        }
    )
    plan = _plan(
        client,
        "Check GET /pet/findByStatus",
        methods=frozenset({"GET", "HEAD"}),
    )
    assert _probes(plan) == [("GET", "/pet/findByStatus?status=available")]
    assert [s.path for s in plan.steps if s.tool == "inspect_spec"] == ["/pet/findByStatus"]
