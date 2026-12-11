"""Tests for the safe HTTP method probing policy."""

from __future__ import annotations

import pytest

from app.security.method_policy import MethodPolicyError, SafeHttpMethodPolicy


@pytest.mark.parametrize("method", ["GET", "get", "HEAD", "OPTIONS"])
def test_safe_methods_allowed_by_default(method: str) -> None:
    policy = SafeHttpMethodPolicy()
    decision = policy.evaluate(method, target_hostname="api.example.com")
    assert decision.allowed is True
    assert decision.is_mutating is False


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_mutating_methods_blocked_by_default(method: str) -> None:
    policy = SafeHttpMethodPolicy()
    with pytest.raises(MethodPolicyError):
        policy.evaluate(
            method,
            target_hostname="api.example.com",
            user_authorized_mutation=True,
        )


def test_llm_cannot_bypass_user_authorization_for_mutating_methods() -> None:
    policy = SafeHttpMethodPolicy(
        allow_mutating_methods=True,
        controlled_target_domains=("staging.example.com",),
    )
    with pytest.raises(MethodPolicyError, match="LLM cannot invoke"):
        policy.evaluate(
            "POST",
            target_hostname="staging.example.com",
            user_authorized_mutation=False,
            requested_by_llm=True,
        )


def test_mutating_method_requires_controlled_target_domain() -> None:
    policy = SafeHttpMethodPolicy(
        allow_mutating_methods=True,
        controlled_target_domains=("staging.example.com",),
    )
    with pytest.raises(MethodPolicyError, match="controlled target domains"):
        policy.evaluate(
            "POST",
            target_hostname="prod.example.com",
            user_authorized_mutation=True,
        )

    allowed = policy.evaluate(
        "POST",
        target_hostname="api.staging.example.com",
        user_authorized_mutation=True,
        requested_by_llm=True,
    )
    assert allowed.allowed is True
    assert allowed.is_mutating is True
