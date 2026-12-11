"""Tests for header, query-string, error-text, and logging secret redaction."""

from __future__ import annotations

import logging

from app.core.logging import SecretRedactionFilter
from app.security.redaction import (
    REDACTED,
    redact_headers,
    redact_mapping,
    redact_text,
    redact_url,
)


def test_redact_headers_scrubs_sensitive_values() -> None:
    headers = {
        "Authorization": "Bearer super-secret-jwt-12345",
        "Cookie": "sessionid=abc123secret",
        "Set-Cookie": "csrftoken=xyz987secret; HttpOnly",
        "X-API-Key": "my-secret-api-key",
        "X-Investigation-Token": "cap-token-secret",
        "Content-Type": "application/json",
    }

    sanitized = redact_headers(headers)
    serialized = str(sanitized)

    for secret in (
        "super-secret-jwt-12345",
        "abc123secret",
        "xyz987secret",
        "my-secret-api-key",
        "cap-token-secret",
    ):
        assert secret not in serialized

    assert sanitized["Authorization"] == REDACTED
    assert sanitized["Cookie"] == REDACTED
    assert sanitized["Set-Cookie"] == REDACTED
    assert sanitized["X-API-Key"] == REDACTED
    assert sanitized["X-Investigation-Token"] == REDACTED
    assert sanitized["Content-Type"] == "application/json"


def test_redact_url_scrubs_query_params_and_userinfo() -> None:
    raw = (
        "https://svcuser:TopSecretPass@api.example.com/v1/orders"
        "?page=2&api_key=secretKey123&access_token=tok999&password=pw123&filter=open"
    )
    sanitized = redact_url(raw)

    for secret in ("TopSecretPass", "secretKey123", "tok999", "pw123"):
        assert secret not in sanitized

    assert "page=2" in sanitized
    assert "filter=open" in sanitized
    assert "api_key=" in sanitized


def test_redact_text_and_mapping_scrub_db_and_provider_secrets() -> None:
    gemini_secret = "AIzaSyTestSecretKey9876543210987654321"
    github_secret = "ghp_TestGitHubToken1234567890abcdef123456"
    db_secret = "PostgresPass42!"

    raw_error = (
        f"Connection error for postgresql+psycopg://admin:{db_secret}@db.internal:5432/triage "
        f"with header Bearer abcdef123456 and keys {gemini_secret} / {github_secret}"
    )
    sanitized = redact_text(raw_error)

    for secret in (db_secret, "abcdef123456", gemini_secret, github_secret):
        assert secret not in sanitized

    nested = redact_mapping(
        {
            "url": "https://api.example.com/items?token=SecretTokenValue",
            "headers": {"X-Auth-Token": "AnotherSecret"},
            "status": 500,
        }
    )
    assert "SecretTokenValue" not in str(nested)
    assert "AnotherSecret" not in str(nested)
    assert nested["status"] == 500


def test_logging_filter_redacts_secrets_before_emission() -> None:
    secret_val = "SuperSecretLoggingToken777"
    record = logging.LogRecord(
        name="test.logger",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Failed probe with api_key=%s on https://api.example.com?token=%s",
        args=(secret_val, secret_val),
        exc_info=None,
    )

    log_filter = SecretRedactionFilter()
    assert log_filter.filter(record) is True
    formatted = record.getMessage()
    assert secret_val not in formatted
    assert REDACTED in formatted


def test_redact_text_is_idempotent() -> None:
    from app.security.redaction import redact_text

    once = redact_text("api_key=abc123 https://api.example.com?token=def456")
    assert "abc123" not in once
    assert "def456" not in once
    assert "]]" not in once
    assert redact_text(once) == once


def test_logging_filter_formats_before_redacting_and_clears_args() -> None:
    record = logging.LogRecord(
        name="test.logger",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Probe %s failed with %d%% loss, api_key=%s",
        args=("orders", 5, "TopSecretValue999"),
        exc_info=None,
    )
    assert SecretRedactionFilter().filter(record) is True
    assert record.args is None
    message = record.getMessage()
    assert "TopSecretValue999" not in message
    assert "orders" in message
    assert "5% loss" in message
