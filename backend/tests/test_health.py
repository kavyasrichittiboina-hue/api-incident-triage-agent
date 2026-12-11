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
