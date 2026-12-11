"""Domain status enumerations for investigation lifecycle and database models."""

from __future__ import annotations

from enum import StrEnum


class InvestigationStatus(StrEnum):
    """Finite state-machine states for an API incident investigation."""

    CREATED = "CREATED"
    PLANNING = "PLANNING"
    INSPECTING_SPEC = "INSPECTING_SPEC"
    PROBING_API = "PROBING_API"
    ANALYZING = "ANALYZING"
    VERIFYING = "VERIFYING"
    GENERATING_REPORT = "GENERATING_REPORT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    DISPATCHING_ISSUE = "DISPATCHING_ISSUE"
    ISSUE_CREATED = "ISSUE_CREATED"
    FAILED = "FAILED"


class StepStatus(StrEnum):
    """Execution status of an individual investigation step."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class EvidenceType(StrEnum):
    """Category of deterministic evidence recorded during investigation."""

    HTTP_PROBE = "HTTP_PROBE"
    OPENAPI_CONTRACT = "OPENAPI_CONTRACT"
    SCHEMA_DIFF = "SCHEMA_DIFF"


class ApprovalDecision(StrEnum):
    """Explicit human approval decision recorded before external GitHub actions."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class DispatchStatus(StrEnum):
    """Status of GitHub issue creation after explicit human approval."""

    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
