"""The UI-facing probe view adds friendly keys without mutating stored evidence."""

from __future__ import annotations

from app.api.serializers import evidence_view

STORED = {
    "method": "POST",
    "requested_url": "http://x/api/users",
    "final_url": "http://x/api/users",
    "elapsed_ms": 120,
    "response_headers": {"server": "uvicorn"},
}


def test_probe_view_adds_ui_field_names_without_mutating_input() -> None:
    view = evidence_view("HTTP_PROBE", STORED)
    assert view["url"] == "http://x/api/users"
    assert view["duration_ms"] == 120
    assert view["headers"] == {"server": "uvicorn"}
    assert "url" not in STORED


def test_other_evidence_types_pass_through_unchanged() -> None:
    data = {"findings": []}
    assert evidence_view("SCHEMA_DIFF", data) is data
