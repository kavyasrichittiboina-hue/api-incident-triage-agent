"""Application configuration loaded and validated via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ROOT_DIR = _BACKEND_DIR.parent


def _parse_csv_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            import json

            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("Expected a JSON list of strings.")
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("Expected a comma-separated string or list of strings.")


class Settings(BaseSettings):
    """Typed backend settings with strict validation and secret-safe defaults."""

    model_config = SettingsConfigDict(
        env_file=(str(_BACKEND_DIR / ".env"), str(_ROOT_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application ---
    APP_NAME: str = "API Incident Triage Agent"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    APP_DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    CORS_ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    CORS_ALLOWED_ORIGIN_REGEX: str | None = (
        r"^https://api-incident-triage-frontend(?:-[A-Za-z0-9-]+)*\.vercel\.app$"
    )

    # --- Database (PostgreSQL) ---
    DATABASE_URL: SecretStr
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_ECHO: bool = False

    # --- Security & Access Control ---
    ALLOWED_TARGET_DOMAINS: Annotated[list[str], NoDecode] = Field(default_factory=list)
    ALLOW_PRIVATE_NETWORK_TARGETS: bool = False
    ALLOW_HTTP_TARGETS: bool = True
    ALLOW_MUTATING_HTTP_METHODS: bool = False
    CONTROLLED_MUTATION_TARGET_DOMAINS: Annotated[list[str], NoDecode] = Field(default_factory=list)
    INVESTIGATION_TOKEN_BYTES: int = Field(default=32, ge=16, le=64)

    # --- HTTP Probe & Specification Guardrails ---
    HTTP_PROBE_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0.0, le=60.0)
    HTTP_PROBE_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0.0, le=30.0)
    HTTP_PROBE_MAX_REDIRECTS: int = Field(default=3, ge=0, le=10)
    HTTP_PROBE_MAX_REQUEST_BYTES: int = Field(default=65536, ge=1024, le=1048576)
    HTTP_PROBE_MAX_RESPONSE_BYTES: int = Field(default=1048576, ge=1024, le=10485760)
    HTTP_PROBE_MAX_RETRIES: int = Field(default=2, ge=0, le=5)
    OPENAPI_FETCH_TIMEOUT_SECONDS: float = Field(default=25.0, gt=0.0, le=60.0)
    OPENAPI_MAX_SPEC_BYTES: int = Field(default=2097152, ge=1024, le=10485760)
    INVESTIGATION_MAX_PROBES: int = Field(default=20, ge=1, le=100)

    # --- Future Milestone Placeholders (unused in Milestone 2) ---
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GITHUB_TOKEN: SecretStr | None = None
    GITHUB_DEFAULT_OWNER: str | None = None
    GITHUB_DEFAULT_REPO: str | None = None

    @field_validator(
        "CORS_ALLOWED_ORIGINS",
        "ALLOWED_TARGET_DOMAINS",
        "CONTROLLED_MUTATION_TARGET_DOMAINS",
        mode="before",
    )
    @classmethod
    def _validate_csv_lists(cls, value: Any) -> list[str]:
        return _parse_csv_list(value)

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("DATABASE_URL cannot be empty.")
        scheme = urlsplit(raw).scheme.lower()
        allowed_prefixes = ("postgresql", "sqlite")
        if not any(scheme == p or scheme.startswith(f"{p}+") for p in allowed_prefixes):
            raise ValueError(
                "DATABASE_URL must use a PostgreSQL driver (e.g. postgresql+psycopg://...)."
            )
        return SecretStr(raw)

    @model_validator(mode="after")
    def _validate_cross_field_rules(self) -> Settings:
        if self.HTTP_PROBE_CONNECT_TIMEOUT_SECONDS > self.HTTP_PROBE_TIMEOUT_SECONDS:
            raise ValueError(
                "HTTP_PROBE_CONNECT_TIMEOUT_SECONDS cannot exceed HTTP_PROBE_TIMEOUT_SECONDS."
            )

        db_scheme = urlsplit(self.DATABASE_URL.get_secret_value()).scheme.lower()
        if self.APP_ENV != "test" and db_scheme.startswith("sqlite"):
            raise ValueError("SQLite DATABASE_URL is only permitted when APP_ENV='test'.")

        if self.APP_ENV == "production":
            if self.APP_DEBUG:
                raise ValueError("APP_DEBUG must be False in production.")
            if self.ALLOW_PRIVATE_NETWORK_TARGETS:
                raise ValueError("ALLOW_PRIVATE_NETWORK_TARGETS must be False in production.")
            if self.ALLOW_MUTATING_HTTP_METHODS and not self.CONTROLLED_MUTATION_TARGET_DOMAINS:
                raise ValueError(
                    "CONTROLLED_MUTATION_TARGET_DOMAINS must be set when mutating methods "
                    "are enabled in production."
                )

        return self

    def safe_summary(self) -> dict[str, Any]:
        """Return non-secret configuration summary suitable for diagnostics."""
        return {
            "app_name": self.APP_NAME,
            "app_env": self.APP_ENV,
            "app_debug": self.APP_DEBUG,
            "log_level": self.LOG_LEVEL,
            "allow_private_network_targets": self.ALLOW_PRIVATE_NETWORK_TARGETS,
            "allow_http_targets": self.ALLOW_HTTP_TARGETS,
            "allow_mutating_http_methods": self.ALLOW_MUTATING_HTTP_METHODS,
            "http_probe_timeout_seconds": self.HTTP_PROBE_TIMEOUT_SECONDS,
            "http_probe_max_redirects": self.HTTP_PROBE_MAX_REDIRECTS,
            "http_probe_max_retries": self.HTTP_PROBE_MAX_RETRIES,
        }

    def __repr__(self) -> str:
        return (
            f"Settings(app_name={self.APP_NAME!r}, app_env={self.APP_ENV!r}, "
            f"database_url=SecretStr('[REDACTED]'))"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return Settings()  # type: ignore[call-arg]
