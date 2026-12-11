"""Reusable secret redaction utilities for logs, URLs, headers, and diagnostics."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

SENSITIVE_HEADER_NAMES: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api-key",
        "x-auth-token",
        "x-access-token",
        "x-refresh-token",
        "x-csrf-token",
        "x-xsrf-token",
        "x-goog-api-key",
        "x-investigation-token",
        "github-token",
        "x-github-token",
    }
)

SENSITIVE_HEADER_SUBSTRINGS: tuple[str, ...] = (
    "secret",
    "token",
    "password",
    "passwd",
    "credential",
    "api-key",
    "api_key",
    "apikey",
    "private-key",
)

SENSITIVE_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        "api_key",
        "apikey",
        "key",
        "secret",
        "client_secret",
        "password",
        "passwd",
        "pwd",
        "auth",
        "authorization",
        "session",
        "session_id",
        "sig",
        "signature",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "private_key",
    }
)

# Patterns for redacting secrets inside free-form error messages and log lines.
_AUTH_SCHEME_PATTERN = re.compile(
    r"(?i)\b(Bearer|Basic|Token)\s+[A-Za-z0-9\-._~+/]+=*"
)
_DB_URL_CREDS_PATTERN = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)([^@\s/]+)(@)"
)
_PROVIDER_TOKEN_PATTERN = re.compile(
    r"\b(?:AIza[0-9A-Za-z\-_]{20,}|ghp_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,}|"
    r"gho_[0-9A-Za-z]{20,}|ghs_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,})\b"
)
_KEY_VALUE_SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"auth[_-]?token|token|client[_-]?secret|x-investigation-token)"
    r"(\s*[=:]\s*)([^\s,;\"'&\]]+)"
)
_QUERY_SECRET_PATTERN = re.compile(
    r"(?i)([?&](?:token|access_token|refresh_token|id_token|api_key|apikey|key|secret|"
    r"client_secret|password|passwd|pwd|auth|sig|signature|x-amz-signature|"
    r"x-amz-credential|x-amz-security-token)=)([^&\s#]+)"
)


def is_sensitive_header(header_name: str) -> bool:
    """Return True if a header name may carry credentials or tokens."""
    normalized = header_name.strip().lower()
    if normalized in SENSITIVE_HEADER_NAMES:
        return True
    return any(marker in normalized for marker in SENSITIVE_HEADER_SUBSTRINGS)


def is_sensitive_query_param(param_name: str) -> bool:
    """Return True if a query parameter name may carry secrets."""
    normalized = param_name.strip().lower()
    if normalized in SENSITIVE_QUERY_PARAMS:
        return True
    return any(
        marker in normalized
        for marker in ("secret", "token", "password", "passwd", "apikey", "api_key")
    )


def redact_headers(headers: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of headers with sensitive values replaced by REDACTED."""
    sanitized: dict[str, Any] = {}
    for key, value in headers.items():
        key_str = str(key)
        if is_sensitive_header(key_str):
            sanitized[key_str] = REDACTED
        else:
            sanitized[key_str] = redact_text(str(value)) if isinstance(value, str) else value
    return sanitized


def redact_url(url: str) -> str:
    """Redact userinfo credentials and sensitive query parameters in a URL."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return redact_text(url)

    netloc = parsed.netloc
    if "@" in netloc:
        userinfo, hostpart = netloc.rsplit("@", 1)
        if ":" in userinfo:
            user, _ = userinfo.split(":", 1)
            netloc = f"{user}:{REDACTED}@{hostpart}"
        else:
            netloc = f"{REDACTED}@{hostpart}"

    if parsed.query:
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        redacted_pairs = [
            (k, REDACTED if is_sensitive_query_param(k) else redact_text(v))
            for k, v in pairs
        ]
        query = urlencode(redacted_pairs, doseq=True)
    else:
        query = ""

    return urlunsplit((parsed.scheme, netloc, parsed.path, query, parsed.fragment))


def redact_text(text: str) -> str:
    """Scrub credentials, auth schemes, DB passwords, query secrets, and token prefixes."""
    if not text:
        return text
    result = _DB_URL_CREDS_PATTERN.sub(rf"\1{REDACTED}\3", text)
    result = _QUERY_SECRET_PATTERN.sub(rf"\1{REDACTED}", result)
    result = _AUTH_SCHEME_PATTERN.sub(rf"\1 {REDACTED}", result)
    result = _PROVIDER_TOKEN_PATTERN.sub(REDACTED, result)
    result = _KEY_VALUE_SECRET_PATTERN.sub(rf"\1\2{REDACTED}", result)
    return result


def redact_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys, headers, URLs, and strings in a mapping."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        key_str = str(key)
        if is_sensitive_header(key_str) or is_sensitive_query_param(key_str):
            sanitized[key_str] = REDACTED
        else:
            sanitized[key_str] = _redact_value(value)
    return sanitized


def _redact_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return redact_mapping(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value
