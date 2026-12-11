"""Tests for pydantic-settings configuration loading, validation, and secret safety."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_rejects_unsupported_database_scheme() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL=SecretStr("mysql://user:pass@localhost:3306/db"),
        )


def test_settings_rejects_sqlite_outside_test_env() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="development",
            DATABASE_URL=SecretStr("sqlite+pysqlite:///:memory:"),
        )


def test_settings_production_guards() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="production",
            APP_DEBUG=True,
            DATABASE_URL=SecretStr("postgresql+psycopg://user:pass@db.example.com:5432/app"),
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="production",
            ALLOW_PRIVATE_NETWORK_TARGETS=True,
            DATABASE_URL=SecretStr("postgresql+psycopg://user:pass@db.example.com:5432/app"),
        )


def test_settings_rejects_connect_timeout_greater_than_total_timeout() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="test",
            DATABASE_URL=SecretStr("sqlite+pysqlite:///:memory:"),
            HTTP_PROBE_TIMEOUT_SECONDS=3.0,
            HTTP_PROBE_CONNECT_TIMEOUT_SECONDS=5.0,
        )


def test_settings_parses_csv_lists_and_hides_secrets() -> None:
    secret_db = "postgresql+psycopg://appuser:VerySecretDbPass99@db.example.com:5432/triage"
    secret_gemini = "AIzaSySecretGeminiKey123456789012345"

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="development",
        DATABASE_URL=SecretStr(secret_db),
        GEMINI_API_KEY=SecretStr(secret_gemini),
        ALLOWED_TARGET_DOMAINS="api.example.com, staging.example.com",  # type: ignore[arg-type]
        CORS_ALLOWED_ORIGINS="https://app.example.com,http://localhost:5173",  # type: ignore[arg-type]
    )

    assert settings.ALLOWED_TARGET_DOMAINS == ["api.example.com", "staging.example.com"]
    assert settings.CORS_ALLOWED_ORIGINS == ["https://app.example.com", "http://localhost:5173"]
    assert "VerySecretDbPass99" not in repr(settings)
    assert secret_gemini not in repr(settings)
    assert "VerySecretDbPass99" not in str(settings.safe_summary())
