"""HTTP probe tool: DNS-pinned, policy-checked, size-capped requests with redacted evidence.

Every outbound request is validated first (scheme, host, resolved IPs), then sent to the
validated IP with the original Host header and TLS SNI, so a second DNS lookup can never
redirect the connection. Redirects are followed manually and re-validated on every hop.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.security.connection_strategy import PinnedConnectionTarget
from app.security.method_policy import (
    SAFE_HTTP_METHODS,
    MethodPolicyError,
    SafeHttpMethodPolicy,
)
from app.security.redaction import (
    is_sensitive_header,
    redact_headers,
    redact_mapping,
    redact_text,
    redact_url,
)
from app.security.url_validation import (
    DestinationValidationError,
    DestinationValidator,
    ValidatedDestination,
)

OUTCOME_RESPONSE = "response"
OUTCOME_BLOCKED = "blocked"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_CONNECT_ERROR = "connect_error"
OUTCOME_TRANSPORT_ERROR = "transport_error"

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_FORBIDDEN_REQUEST_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te", "trailer"}
)


class ProbeRequestError(ValueError):
    """Raised when a probe request itself is malformed or exceeds configured limits."""


@dataclass(frozen=True, slots=True)
class ProbeRequest:
    """A single probe requested by the agent or the user."""

    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    json_body: Any = None
    user_authorized_mutation: bool = False
    requested_by_llm: bool = True
    redact_body: bool = True


@dataclass(slots=True)
class ProbeResult:
    """Redacted, JSON-serializable record of what actually happened."""

    outcome: str
    method: str
    requested_url: str
    final_url: str | None = None
    status_code: int | None = None
    response_headers: dict[str, Any] = field(default_factory=dict)
    body_text: str | None = None
    body_truncated: bool = False
    elapsed_ms: int = 0
    attempts: int = 0
    redirects: list[dict[str, Any]] = field(default_factory=list)
    request_headers: dict[str, Any] = field(default_factory=dict)
    request_body: Any = None
    error: str | None = None

    def to_evidence(self) -> dict[str, Any]:
        """Return a JSON-serializable dict suitable for an EvidenceItem."""
        return asdict(self)


def _render_body(raw: bytes, truncated: bool, content_type: str, *, redact: bool = True) -> str:
    text = raw.decode("utf-8", errors="replace")
    if not redact:
        return text
    if "json" in content_type.lower() and not truncated:
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            return redact_text(text)
        return json.dumps(redact_mapping({"_": parsed})["_"], ensure_ascii=False)
    return redact_text(text)


class HttpProbeTool:
    """Executes real HTTP requests safely and returns structured evidence."""

    def __init__(
        self,
        *,
        validator: DestinationValidator,
        method_policy: SafeHttpMethodPolicy,
        timeout_seconds: float = 10.0,
        connect_timeout_seconds: float = 5.0,
        max_request_bytes: int = 65536,
        max_response_bytes: int = 1048576,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._validator = validator
        self._policy = method_policy
        self._total_timeout = timeout_seconds
        self._timeout = httpx.Timeout(timeout_seconds, connect=connect_timeout_seconds)
        self._max_request_bytes = max_request_bytes
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries
        self._backoff = retry_backoff_seconds
        self._transport = transport

    async def run(self, request: ProbeRequest) -> ProbeResult:
        """Run one probe. Never raises for expected failures; reports them as evidence."""
        started = time.monotonic()
        method = request.method.strip().upper()
        result = ProbeResult(
            outcome=OUTCOME_TRANSPORT_ERROR,
            method=method,
            requested_url=redact_url(request.url),
            request_headers=redact_headers(request.headers),
        )
        try:
            await self._execute(request, method, result)
        except (DestinationValidationError, MethodPolicyError, ProbeRequestError) as exc:
            result.outcome = OUTCOME_BLOCKED
            result.error = redact_text(str(exc))
        except (httpx.TimeoutException, TimeoutError):
            result.outcome = OUTCOME_TIMEOUT
            result.error = f"Request timed out (limit {self._total_timeout}s)."
        except httpx.ConnectError as exc:
            result.outcome = OUTCOME_CONNECT_ERROR
            result.error = redact_text(f"Could not connect: {exc}")
        except httpx.HTTPError as exc:
            result.outcome = OUTCOME_TRANSPORT_ERROR
            result.error = redact_text(f"HTTP transport error: {exc}")
        result.elapsed_ms = int((time.monotonic() - started) * 1000)
        return result

    async def _execute(self, request: ProbeRequest, method: str, result: ProbeResult) -> None:
        body = self._encode_body(request.json_body)
        headers = self._clean_headers(request.headers, has_body=body is not None)
        if request.json_body is not None:
            result.request_body = redact_mapping({"_": request.json_body})["_"]

        dest = await asyncio.to_thread(self._validator.validate_url, request.url)
        self._evaluate_method(request, method, dest)

        async with httpx.AsyncClient(
            transport=self._transport,
            timeout=self._timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            hop = 0
            while True:
                status, resp_headers, raw, truncated = await self._send_with_retries(
                    client, method, dest, headers, body, result
                )
                result.status_code = status
                result.final_url = redact_url(dest.normalized_url)
                result.response_headers = redact_headers(dict(resp_headers.items()))
                result.body_truncated = truncated
                result.body_text = _render_body(
                    raw, truncated, resp_headers.get("content-type", ""), redact=request.redact_body
                )

                location = resp_headers.get("location")
                if status not in _REDIRECT_STATUSES or not location:
                    result.outcome = OUTCOME_RESPONSE
                    return
                dest, method, headers, body = await self._follow_redirect(
                    request, status, dest, method, headers, body, location, hop, result
                )
                hop += 1

    async def _follow_redirect(
        self,
        request: ProbeRequest,
        status: int,
        dest: ValidatedDestination,
        method: str,
        headers: dict[str, str],
        body: bytes | None,
        location: str,
        hop: int,
        result: ProbeResult,
    ) -> tuple[ValidatedDestination, str, dict[str, str], bytes | None]:
        target_url = urljoin(dest.normalized_url, location.strip())
        record: dict[str, Any] = {
            "from": redact_url(dest.normalized_url),
            "status": status,
            "to": redact_url(target_url),
            "allowed": False,
        }
        result.redirects.append(record)

        new_dest = await asyncio.to_thread(
            self._validator.validate_redirect,
            current_url=dest.normalized_url,
            location_header=location,
            redirect_count=hop,
        )

        new_method = method
        new_body = body
        new_headers = dict(headers)
        if (status == 303 and method != "HEAD") or (status in (301, 302) and method == "POST"):
            new_method, new_body = "GET", None
            new_headers = {k: v for k, v in new_headers.items() if k.lower() != "content-type"}

        host_changed = new_dest.hostname != dest.hostname
        downgraded = dest.scheme == "https" and new_dest.scheme == "http"
        if host_changed or downgraded:
            new_headers = {k: v for k, v in new_headers.items() if not is_sensitive_header(k)}

        self._evaluate_method(request, new_method, new_dest)
        record["allowed"] = True
        return new_dest, new_method, new_headers, new_body

    def _evaluate_method(
        self, request: ProbeRequest, method: str, dest: ValidatedDestination
    ) -> None:
        self._policy.evaluate(
            method,
            target_hostname=dest.hostname,
            user_authorized_mutation=request.user_authorized_mutation,
            requested_by_llm=request.requested_by_llm,
        )

    async def _send_with_retries(
        self,
        client: httpx.AsyncClient,
        method: str,
        dest: ValidatedDestination,
        headers: dict[str, str],
        body: bytes | None,
        result: ProbeResult,
    ) -> tuple[int, httpx.Headers, bytes, bool]:
        allowed = 1 + (self._max_retries if method in SAFE_HTTP_METHODS else 0)
        for attempt in range(allowed):
            result.attempts += 1
            try:
                return await self._send_once(client, method, dest, headers, body)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if attempt + 1 >= allowed:
                    raise
                await asyncio.sleep(self._backoff * (2**attempt))
        raise RuntimeError("unreachable")  # pragma: no cover

    async def _send_once(
        self,
        client: httpx.AsyncClient,
        method: str,
        dest: ValidatedDestination,
        headers: dict[str, str],
        body: bytes | None,
    ) -> tuple[int, httpx.Headers, bytes, bool]:
        target = PinnedConnectionTarget.from_validated_destination(dest)
        parts = urlsplit(dest.normalized_url)
        ip = dest.selected_ip
        ip_host = f"[{ip}]" if ":" in ip else ip
        pinned_url = urlunsplit(
            (dest.scheme, f"{ip_host}:{dest.port}", parts.path or "/", parts.query, "")
        )
        extensions: dict[str, Any] = {}
        if dest.scheme == "https":
            extensions["sni_hostname"] = target.sni_hostname

        req = client.build_request(
            method,
            pinned_url,
            headers={**headers, "Host": target.host_header},
            content=body,
            extensions=extensions,
        )

        chunks: list[bytes] = []
        total = 0
        truncated = False
        async with asyncio.timeout(self._total_timeout):
            response = await client.send(req, stream=True)
            try:
                async for chunk in response.aiter_bytes():
                    remaining = self._max_response_bytes - total
                    if len(chunk) > remaining:
                        chunks.append(chunk[:remaining])
                        truncated = True
                        break
                    chunks.append(chunk)
                    total += len(chunk)
            finally:
                await response.aclose()
        return response.status_code, response.headers, b"".join(chunks), truncated

    def _encode_body(self, json_body: Any) -> bytes | None:
        if json_body is None:
            return None
        try:
            raw = json.dumps(json_body).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ProbeRequestError(f"Request body is not JSON-serializable: {exc}") from exc
        if len(raw) > self._max_request_bytes:
            raise ProbeRequestError(
                f"Request body too large ({len(raw)} > {self._max_request_bytes} bytes)."
            )
        return raw

    @staticmethod
    def _clean_headers(headers: Mapping[str, str], *, has_body: bool) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for name, value in headers.items():
            name_s, value_s = str(name).strip(), str(value)
            if any(ch in name_s + value_s for ch in "\r\n\x00"):
                raise ProbeRequestError("Header names and values must not contain control chars.")
            if not name_s or name_s.lower() in _FORBIDDEN_REQUEST_HEADERS:
                continue
            cleaned[name_s] = value_s
        if has_body and not any(name.lower() == "content-type" for name in cleaned):
            cleaned["Content-Type"] = "application/json"
        return cleaned
