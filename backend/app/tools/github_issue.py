"""GitHub issue tool. Only call this after a verified human approval and a dispatch record."""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

GITHUB_API = "https://api.github.com"
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_MAX_TITLE = 256
_MAX_BODY = 60000


@dataclass(frozen=True, slots=True)
class IssueResult:
    ok: bool
    issue_url: str | None = None
    issue_number: int | None = None
    error: str | None = None


def _valid_name(value: str) -> bool:
    return bool(_NAME.match(value)) and value not in {".", ".."}


class GitHubIssueTool:
    def __init__(
        self,
        *,
        token: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._token = token
        self._transport = transport
        self._timeout = timeout_seconds

    async def create_issue(self, *, owner: str, repo: str, title: str, body: str) -> IssueResult:
        if not (_valid_name(owner) and _valid_name(repo)):
            return IssueResult(ok=False, error="Invalid repository owner or name.")
        url = f"{GITHUB_API}/repos/{owner}/{repo}/issues"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        payload = {"title": title[:_MAX_TITLE], "body": body[:_MAX_BODY]}
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=self._timeout
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TransportError as exc:
            return IssueResult(ok=False, error=f"GitHub unreachable ({type(exc).__name__}).")
        status = response.status_code
        if status == 201:
            try:
                data = response.json()
                html_url = data["html_url"]
                number = int(data["number"])
            except (KeyError, TypeError, ValueError):
                return IssueResult(ok=False, error="GitHub returned an unexpected response.")
            if not isinstance(html_url, str) or not html_url.startswith("https://github.com/"):
                return IssueResult(ok=False, error="GitHub returned an unexpected issue URL.")
            return IssueResult(ok=True, issue_url=html_url, issue_number=number)
        if status in {401, 403}:
            return IssueResult(
                ok=False, error=f"GitHub rejected the token or permissions (HTTP {status})."
            )
        if status in {404, 410}:
            return IssueResult(ok=False, error="Repository not found or the token has no access.")
        if status == 422:
            return IssueResult(ok=False, error="GitHub rejected the issue content (HTTP 422).")
        return IssueResult(ok=False, error=f"GitHub request failed (HTTP {status}).")
