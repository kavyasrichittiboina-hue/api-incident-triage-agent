"""Offline tests for evidence persistence (no database needed)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from app.services.evidence_recorder import (
    MAX_EVIDENCE_BYTES,
    EvidenceRecorder,
    EvidenceTypes,
    bound_evidence,
)
from app.tools.openapi_inspector import compare_response


class FakeSink:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def add_evidence(
        self,
        *,
        investigation_id: uuid.UUID,
        evidence_type: Any,
        source_tool: str,
        evidence_data: dict[str, Any],
    ) -> dict[str, Any]:
        row = {
            "investigation_id": investigation_id,
            "evidence_type": evidence_type,
            "source_tool": source_tool,
            "evidence_data": evidence_data,
        }
        self.rows.append(row)
        return row


@dataclass
class FakeProbeResult:
    outcome: str
    status_code: int | None
    body_text: str | None


def _recorder() -> tuple[EvidenceRecorder, FakeSink, uuid.UUID]:
    sink = FakeSink()
    inv = uuid.uuid4()
    types = EvidenceTypes(probe="P", inspection="I", comparison="C")
    return EvidenceRecorder(sink=sink, investigation_id=inv, types=types), sink, inv


def test_probe_result_is_stored_with_source_and_type() -> None:
    recorder, sink, inv = _recorder()
    recorder.record_probe(FakeProbeResult("response", 500, '{"error": "x"}'))
    row = sink.rows[0]
    assert row["investigation_id"] == inv
    assert row["evidence_type"] == "P"
    assert row["source_tool"] == "http_probe"
    assert row["evidence_data"]["status_code"] == 500


def test_comparison_findings_are_stored_with_endpoint() -> None:
    recorder, sink, _ = _recorder()
    contract = {"responses": {"201": {"schema": None}}}
    comparison = compare_response(contract, 500, '{"error": "boom"}')
    recorder.record_comparison(
        comparison, method="post", endpoint_url="https://api.example.com/api/users"
    )
    data = sink.rows[0]["evidence_data"]
    assert sink.rows[0]["source_tool"] == "contract_comparison"
    assert data["method"] == "POST"
    assert data["findings"][0]["kind"] == "undocumented_status"


def test_oversized_evidence_is_truncated_not_dropped() -> None:
    big = {"body_text": "a" * (MAX_EVIDENCE_BYTES + 10)}
    bounded = bound_evidence(big)
    assert bounded["_truncated"] is True
    assert len(json.dumps(bounded)) < 5_000


def test_evidence_is_json_safe() -> None:
    recorder, sink, _ = _recorder()
    recorder.record_inspection({"outcome": "ok", "id": uuid.uuid4()})
    json.dumps(sink.rows[0]["evidence_data"])
