"""Offline tests for the GitHub issue tool (mock transport, no network)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx

from app.tools.github_issue import GitHubIssueTool, IssueResult


def _tool(handler: Callable[[httpx.Request], httpx.Response]) -> GitHubIssueTool:
    return GitHubIssueTool(token="tok-secret", transport=httpx.MockTransport(handler))


def _create(tool: GitHubIssueTool, owner: str = "octo", repo: str = "demo") -> IssueResult:
    return asyncio.run(tool.create_issue(owner=owner, repo=repo, title="T", body="B"))


def test_success_returns_issue_url_and_uses_header_auth() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization", "")
        return httpx.Response(
            201, json={"html_url": "https://github.com/octo/demo/issues/7", "number": 7}
        )

    result = _create(_tool(handler))
    assert result.ok is True
    assert result.issue_url == "https://github.com/octo/demo/issues/7"
    assert result.issue_number == 7
    assert seen["method"] == "POST"
    assert seen["path"] == "/repos/octo/demo/issues"
    assert seen["auth"] == "Bearer tok-secret"
    assert "tok-secret" not in seen["url"]


def test_unauthorized_and_not_found_are_clear_errors() -> None:
    assert "token" in (_create(_tool(lambda r: httpx.Response(401))).error or "")
    assert "not found" in (_create(_tool(lambda r: httpx.Response(404))).error or "")


def test_invalid_repo_name_never_touches_the_network() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network must not be used")

    assert _create(_tool(never), owner="../etc", repo="demo").ok is False
    assert _create(_tool(never), owner="octo", repo="..").ok is False


def test_unexpected_issue_url_is_rejected() -> None:
    bad = httpx.Response(201, json={"html_url": "https://evil.example.com/x", "number": 1})
    assert _create(_tool(lambda r: bad)).ok is False


def test_network_failure_does_not_raise_or_leak_token() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tok-secret exploded")

    result = _create(_tool(boom))
    assert result.ok is False
    assert "tok-secret" not in (result.error or "")
