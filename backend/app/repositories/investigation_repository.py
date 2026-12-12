"""Repository layer for investigations, steps, evidence, reports, approvals, and dispatches."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models.enums import (
    ApprovalDecision,
    DispatchStatus,
    EvidenceType,
    InvestigationStatus,
    StepStatus,
)
from app.models.investigation import (
    ApprovalRecord,
    BugReport,
    Evidence,
    GitHubIssueDispatch,
    Investigation,
    InvestigationStep,
)
from app.security.access_control import verify_capability_token


class StateTransitionError(ValueError):
    """Raised when an atomic investigation state transition or approval guard fails."""


class InvestigationRepository:
    """Data-access abstraction for investigation lifecycle persistence."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_investigation(
        self,
        *,
        access_token_hash: str,
        user_prompt: str,
        target_url: str,
        owner_label: str | None = None,
        openapi_spec_url: str | None = None,
        openapi_metadata: dict[str, Any] | None = None,
        lifecycle_metadata: dict[str, Any] | None = None,
    ) -> Investigation:
        """Persist a new Investigation in CREATED status."""
        investigation = Investigation(
            access_token_hash=access_token_hash,
            owner_label=owner_label,
            user_prompt=user_prompt,
            target_url=target_url,
            openapi_spec_url=openapi_spec_url,
            openapi_metadata=openapi_metadata,
            status=InvestigationStatus.CREATED,
            lifecycle_metadata=lifecycle_metadata or {},
        )
        self.session.add(investigation)
        self.session.flush()
        return investigation

    def get_by_id(self, investigation_id: uuid.UUID) -> Investigation | None:
        """Fetch an investigation by UUID."""
        stmt = select(Investigation).where(Investigation.id == investigation_id)
        return self.session.scalar(stmt)

    def get_authorized(
        self,
        investigation_id: uuid.UUID,
        raw_token: str,
    ) -> Investigation | None:
        """Fetch an investigation only if the raw capability token matches its stored hash."""
        investigation = self.get_by_id(investigation_id)
        if investigation is None:
            return None
        if not verify_capability_token(raw_token, investigation.access_token_hash):
            return None
        return investigation

    def transition_status(
        self,
        investigation_id: uuid.UUID,
        *,
        expected_status: InvestigationStatus,
        new_status: InvestigationStatus,
        failure_reason: str | None = None,
    ) -> bool:
        """Atomically transition investigation status if current status matches expected_status."""
        stmt = (
            update(Investigation)
            .where(
                Investigation.id == investigation_id,
                Investigation.status == expected_status,
            )
            .values(
                status=new_status,
                failure_reason=failure_reason,
                updated_at=utc_now(),
            )
        )
        result = self.session.execute(stmt)
        self.session.expire_all()
        rowcount = getattr(result, "rowcount", 0)
        return int(rowcount or 0) == 1

    def add_step(
        self,
        *,
        investigation_id: uuid.UUID,
        step_order: int,
        step_name: str,
        progress_message: str,
        status: StepStatus = StepStatus.PENDING,
    ) -> InvestigationStep:
        """Append a progress step to an investigation."""
        step = InvestigationStep(
            investigation_id=investigation_id,
            step_order=step_order,
            step_name=step_name,
            status=status,
            progress_message=progress_message,
            started_at=utc_now() if status == StepStatus.RUNNING else None,
        )
        self.session.add(step)
        self.session.flush()
        return step

    def complete_step(
        self,
        step: InvestigationStep,
        *,
        status: StepStatus,
        progress_message: str,
    ) -> InvestigationStep:
        """Record the final status of a step."""
        step.status = status
        step.progress_message = progress_message
        step.completed_at = utc_now()
        if step.started_at is None:
            step.started_at = step.completed_at
        self.session.flush()
        return step

    def list_steps(self, investigation_id: uuid.UUID) -> list[InvestigationStep]:
        """Return the steps of an investigation in execution order."""
        stmt = (
            select(InvestigationStep)
            .where(InvestigationStep.investigation_id == investigation_id)
            .order_by(InvestigationStep.step_order)
        )
        return list(self.session.scalars(stmt))

    def list_investigations(
        self, *, access_token_hash: str | None = None, limit: int = 50
    ) -> list[Investigation]:
        """Return recent investigations, newest first, optionally scoped to one owner token."""
        stmt = select(Investigation).order_by(Investigation.created_at.desc()).limit(limit)
        if access_token_hash is not None:
            stmt = stmt.where(Investigation.access_token_hash == access_token_hash)
        return list(self.session.scalars(stmt))

    def add_evidence(
        self,
        *,
        investigation_id: uuid.UUID,
        evidence_type: EvidenceType,
        source_tool: str,
        evidence_data: dict[str, Any],
    ) -> Evidence:
        """Persist an immutable tool-observed Evidence item."""
        item = Evidence(
            investigation_id=investigation_id,
            evidence_type=evidence_type,
            source_tool=source_tool,
            evidence_data=evidence_data,
        )
        self.session.add(item)
        self.session.flush()
        return item

    def create_bug_report(
        self,
        *,
        investigation_id: uuid.UUID,
        version: int,
        title: str,
        body: str,
        verified_findings: list[dict[str, Any]],
        ai_hypotheses: list[dict[str, Any]],
        report_hash: str,
    ) -> BugReport:
        """Persist a versioned BugReport with separated verified findings and AI hypotheses."""
        report = BugReport(
            investigation_id=investigation_id,
            version=version,
            title=title,
            body=body,
            verified_findings=verified_findings,
            ai_hypotheses=ai_hypotheses,
            report_hash=report_hash,
        )
        self.session.add(report)
        self.session.flush()
        return report

    def record_approval(
        self,
        *,
        investigation_id: uuid.UUID,
        bug_report_id: uuid.UUID,
        expected_report_hash: str,
        decision: ApprovalDecision,
        approver_identifier: str,
        comment: str | None = None,
    ) -> ApprovalRecord:
        """Verify report binding; atomically move AWAITING_APPROVAL to APPROVED or REJECTED."""
        report = self.session.scalar(
            select(BugReport).where(
                BugReport.id == bug_report_id,
                BugReport.investigation_id == investigation_id,
            )
        )
        if report is None:
            raise StateTransitionError("Bug report does not exist for this investigation.")
        if report.report_hash != expected_report_hash:
            raise StateTransitionError("Report hash mismatch; stale approval rejected.")

        target_status = (
            InvestigationStatus.APPROVED
            if decision == ApprovalDecision.APPROVED
            else InvestigationStatus.REJECTED
        )
        transitioned = self.transition_status(
            investigation_id,
            expected_status=InvestigationStatus.AWAITING_APPROVAL,
            new_status=target_status,
        )
        if not transitioned:
            raise StateTransitionError(
                "Investigation is not in AWAITING_APPROVAL status for decision recording."
            )

        approval = ApprovalRecord(
            investigation_id=investigation_id,
            bug_report_id=report.id,
            report_version=report.version,
            report_hash=report.report_hash,
            decision=decision,
            approver_identifier=approver_identifier,
            comment=comment,
        )
        self.session.add(approval)
        self.session.flush()
        return approval

    def create_github_dispatch(
        self,
        *,
        investigation_id: uuid.UUID,
        approval_record_id: uuid.UUID,
        idempotency_key: str,
        repository_owner: str,
        repository_name: str,
    ) -> GitHubIssueDispatch:
        """Create a guarded GitHub dispatch record only when backed by an APPROVED record."""
        approval = self.session.scalar(
            select(ApprovalRecord).where(
                ApprovalRecord.id == approval_record_id,
                ApprovalRecord.investigation_id == investigation_id,
            )
        )
        if approval is None or approval.decision != ApprovalDecision.APPROVED:
            raise StateTransitionError(
                "GitHub dispatch requires an APPROVED ApprovalRecord for this investigation."
            )

        transitioned = self.transition_status(
            investigation_id,
            expected_status=InvestigationStatus.APPROVED,
            new_status=InvestigationStatus.DISPATCHING_ISSUE,
        )
        if not transitioned:
            raise StateTransitionError(
                "Investigation must be in APPROVED status to start GitHub dispatch."
            )

        dispatch = GitHubIssueDispatch(
            investigation_id=investigation_id,
            approval_record_id=approval.id,
            dispatch_status=DispatchStatus.PENDING,
            idempotency_key=idempotency_key,
            repository_owner=repository_owner,
            repository_name=repository_name,
        )
        self.session.add(dispatch)
        self.session.flush()
        return dispatch
