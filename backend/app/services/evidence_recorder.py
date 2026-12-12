"""Persist tool observations as immutable Evidence.

Only tool output is stored here (probe results, extracted contracts, deterministic
comparison findings). LLM text never goes through this path, which is what keeps
verified evidence separate from hypotheses.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from typing import Any, Protocol

MAX_EVIDENCE_BYTES = 200_000
_PREVIEW_CHARS = 2_000

SOURCE_PROBE = "http_probe"
SOURCE_INSPECTOR = "openapi_inspector"
SOURCE_COMPARISON = "contract_comparison"


class EvidenceSink(Protocol):
    def add_evidence(
        self,
        *,
        investigation_id: uuid.UUID,
        evidence_type: Any,
        source_tool: str,
        evidence_data: dict[str, Any],
    ) -> Any: ...


@dataclasses.dataclass(frozen=True, slots=True)
class EvidenceTypes:
    """The EvidenceType members used for each kind of observation."""

    probe: Any
    inspection: Any
    comparison: Any


def _as_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    to_evidence = getattr(obj, "to_evidence", None)
    if callable(to_evidence):
        result = to_evidence()
        if isinstance(result, dict):
            return result
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    model_dump = getattr(obj, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(mode="json")
        if isinstance(dumped, dict):
            return dumped
    raise TypeError(f"Cannot convert {type(obj).__name__} to evidence data.")


def bound_evidence(data: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe copy that is guaranteed to fit the size cap."""
    text = json.dumps(data, ensure_ascii=False, default=str)
    size = len(text.encode("utf-8"))
    if size <= MAX_EVIDENCE_BYTES:
        loaded: dict[str, Any] = json.loads(text)
        return loaded
    return {
        "_truncated": True,
        "original_bytes": size,
        "preview": text[:_PREVIEW_CHARS],
    }


def default_evidence_types() -> EvidenceTypes:
    """Map each observation kind to the project's EvidenceType enum."""
    from app.models.enums import EvidenceType

    return EvidenceTypes(
        probe=EvidenceType.HTTP_PROBE,
        inspection=EvidenceType.OPENAPI_CONTRACT,
        comparison=EvidenceType.SCHEMA_DIFF,
    )


class EvidenceRecorder:
    """Stores tool results for one investigation."""

    def __init__(
        self,
        *,
        sink: EvidenceSink,
        investigation_id: uuid.UUID,
        types: EvidenceTypes,
    ) -> None:
        self._sink = sink
        self._investigation_id = investigation_id
        self._types = types

    def _store(self, evidence_type: Any, source: str, data: dict[str, Any]) -> Any:
        return self._sink.add_evidence(
            investigation_id=self._investigation_id,
            evidence_type=evidence_type,
            source_tool=source,
            evidence_data=bound_evidence(data),
        )

    def record_probe(self, result: Any) -> Any:
        return self._store(self._types.probe, SOURCE_PROBE, _as_dict(result))

    def record_inspection(self, inspection: Any) -> Any:
        return self._store(self._types.inspection, SOURCE_INSPECTOR, _as_dict(inspection))

    def record_comparison(
        self, comparison: dict[str, Any], *, method: str, endpoint_url: str
    ) -> Any:
        data = {"method": method.upper(), "endpoint_url": endpoint_url, **comparison}
        return self._store(self._types.comparison, SOURCE_COMPARISON, data)
