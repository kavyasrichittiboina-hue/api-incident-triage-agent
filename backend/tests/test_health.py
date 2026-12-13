"""Tests for FastAPI application factory and /health endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_endpoint_returns_honest_liveness_status(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "status": "ok",
        "service": "API Incident Triage Agent",
        "environment": "test",
        "database": "not_checked",
    }


def test_cors_allows_vercel_frontend_and_rejects_untrusted_origin(
    test_settings: Settings,
) -> None:
    app = create_app(settings=test_settings)
    client = TestClient(app)

    allowed = client.options(
        "/api/investigations",
        headers={
            "Origin": "https://api-incident-triage-frontend.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-Investigation-Token",
        },
    )
    assert allowed.status_code == 200
    assert (
        allowed.headers.get("access-control-allow-origin")
        == "https://api-incident-triage-frontend.vercel.app"
    )

    preview = client.options(
        "/api/investigations",
        headers={
            "Origin": "https://api-incident-triage-frontend-abc123-team.vercel.app",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preview.status_code == 200

    blocked = client.options(
        "/api/investigations",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert blocked.status_code == 400
    assert "access-control-allow-origin" not in blocked.headers
