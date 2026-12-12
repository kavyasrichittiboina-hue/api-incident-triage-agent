"""The recorder's default type mapping must use real EvidenceType members."""

from __future__ import annotations

from app.models.enums import EvidenceType
from app.services.evidence_recorder import default_evidence_types


def test_default_evidence_types_use_real_enum_members() -> None:
    types = default_evidence_types()
    assert types.probe is EvidenceType.HTTP_PROBE
    assert types.inspection is EvidenceType.OPENAPI_CONTRACT
    assert types.comparison is EvidenceType.SCHEMA_DIFF
