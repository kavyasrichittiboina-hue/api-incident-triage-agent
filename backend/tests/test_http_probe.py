"""Offline tests for the DNS-pinned HTTP probe tool (httpx.MockTransport, fake resolver)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx

from app.security.method_policy import SafeHttpMethodPolicy
from app.security.url_validation import DestinationValidator
from app.tools.http_probe import HttpProbeTool, ProbeRequest, ProbeResult

PUBLIC_IP = "93.184.216.34"
HOSTS = {
    "api.example.com": PUBLIC_IP,
    "other.example.com": "151.101.1.69",
    "internal.example.com": "169.254.169.254",
    "private.example.com": "10.0.0.5",
}


def _resolver(hostname: str, port: int) -> list[str]:
    return [HOSTS[hostname]]


def _never(request: httpx.Request) -> httpx.Response:
    raise AssertionError("The network must not be touched for this request.")


def make_tool(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    policy: SafeHttpMethodPolicy | None = None,
    max_redirects: int = 3,
    **tool_kwargs: Any,
) -> HttpProbeTool:
    validator = DestinationValidator(resolver=_resolver, max_redirects=max_redirects)
    return HttpProbeTool(
        validator=validator,
        method_policy=policy or SafeHttpMethodPolicy(),
        transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0.0,
        **tool_kwargs,
    )


def run(tool: HttpProbeTool, request: ProbeRequest) -> ProbeResult:
    return asyncio.run(tool.run(request))


def test_get_is_pinned_to_validated_ip_with_host_and_sni() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "ok"})

    result = run(
        make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/api/healthy")
    )
    assert result.outcome == "response"
    assert result.status_code == 200
    assert len(seen) == 1
    assert seen[0].url.host == PUBLIC_IP
    assert seen[0].headers["host"] == "api.example.com"
    assert seen[0].extensions["sni_hostname"] == "api.example.com"
    assert json.loads(result.body_text or "") == {"status": "ok"}


def test_private_ip_is_blocked_without_network_call() -> None:
    result = run(make_tool(_never), ProbeRequest(method="GET", url="https://private.example.com/"))
    assert result.outcome == "blocked"
    assert result.status_code is None


def test_mutating_method_blocked_by_default() -> None:
    result = run(
        make_tool(_never),
        ProbeRequest(method="POST", url="https://api.example.com/api/users", json_body={"a": 1}),
    )
    assert result.outcome == "blocked"
    assert "blocked by policy" in (result.error or "")


def test_post_allowed_for_controlled_domain_with_user_authorization() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(500, json={"error": "internal_error"})

    policy = SafeHttpMethodPolicy(
        allow_mutating_methods=True, controlled_target_domains=("example.com",)
    )
    result = run(
        make_tool(handler, policy=policy),
        ProbeRequest(
            method="POST",
            url="https://api.example.com/api/users",
            json_body={"name": "Ann"},
            user_authorized_mutation=True,
        ),
    )
    assert result.outcome == "response"
    assert result.status_code == 500
    assert seen[0].method == "POST"
    assert json.loads(seen[0].content) == {"name": "Ann"}


def test_redirect_to_cloud_metadata_ip_is_blocked() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"Location": "http://internal.example.com/latest"})

    result = run(make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/"))
    assert result.outcome == "blocked"
    assert len(calls) == 1
    assert result.status_code == 302
    assert result.redirects[0]["allowed"] is False


def test_safe_redirect_is_followed_and_recorded() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(302, headers={"Location": "/new"})
        return httpx.Response(200, json={"ok": True})

    result = run(make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/old"))
    assert result.outcome == "response"
    assert result.status_code == 200
    assert len(result.redirects) == 1
    assert result.redirects[0]["allowed"] is True
    assert (result.final_url or "").endswith("/new")


def test_cross_host_redirect_strips_credentials() -> None:
    auth_seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth_seen.append(request.headers.get("authorization"))
        if request.headers["host"] == "api.example.com":
            return httpx.Response(302, headers={"Location": "https://other.example.com/x"})
        return httpx.Response(200, json={"ok": True})

    result = run(
        make_tool(handler),
        ProbeRequest(
            method="GET",
            url="https://api.example.com/",
            headers={"Authorization": "Bearer topsecretvalue1"},
        ),
    )
    assert result.outcome == "response"
    assert auth_seen == ["Bearer topsecretvalue1", None]
    assert "topsecretvalue1" not in json.dumps(result.to_evidence())


def test_redirect_limit_is_enforced() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"Location": "/next"})

    result = run(
        make_tool(handler, max_redirects=2),
        ProbeRequest(method="GET", url="https://api.example.com/"),
    )
    assert result.outcome == "blocked"
    assert "Redirect limit" in (result.error or "")
    assert len(calls) == 3


def test_response_body_is_truncated_at_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000)

    result = run(
        make_tool(handler, max_response_bytes=1024),
        ProbeRequest(method="GET", url="https://api.example.com/"),
    )
    assert result.outcome == "response"
    assert result.body_truncated is True
    assert len(result.body_text or "") == 1024


def test_read_timeout_is_reported_and_not_retried() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("slow")

    result = run(make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/"))
    assert result.outcome == "timeout"
    assert len(calls) == 1


def test_connect_error_is_retried_for_safe_methods() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"ok": True})

    result = run(make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/"))
    assert result.outcome == "response"
    assert result.attempts == 2


def test_secrets_in_response_are_redacted_in_evidence() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"token": "leakedvalue123", "ok": True},
            headers={"Set-Cookie": "sid=cookievalue456"},
        )

    result = run(make_tool(handler), ProbeRequest(method="GET", url="https://api.example.com/"))
    serialized = json.dumps(result.to_evidence())
    assert "leakedvalue123" not in serialized
    assert "cookievalue456" not in serialized
    assert json.loads(result.body_text or "") == {"token": "[REDACTED]", "ok": True}


def test_caller_supplied_host_header_is_ignored() -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"])
        return httpx.Response(200)

    run(
        make_tool(handler),
        ProbeRequest(
            method="GET", url="https://api.example.com/", headers={"Host": "evil.internal"}
        ),
    )
    assert hosts == ["api.example.com"]


def test_header_injection_is_rejected() -> None:
    result = run(
        make_tool(_never),
        ProbeRequest(
            method="GET",
            url="https://api.example.com/",
            headers={"X-Test": "a\r\nInjected: 1"},
        ),
    )
    assert result.outcome == "blocked"


def test_oversized_request_body_is_rejected() -> None:
    result = run(
        make_tool(_never, max_request_bytes=1024),
        ProbeRequest(method="POST", url="https://api.example.com/", json_body={"a": "x" * 5000}),
    )
    assert result.outcome == "blocked"
    assert "too large" in (result.error or "")
