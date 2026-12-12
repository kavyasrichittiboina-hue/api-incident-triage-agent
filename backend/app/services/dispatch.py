"""Dispatch service: create a GitHub issue only for a persisted, current human approval.

Safety properties (each covered by tests):
- The investigation must be APPROVED and a persisted APPROVED ApprovalRecord must exist.
- The approval must be bound to the stored report (same hash and version), and no newer
  report version may exist.
- The target repository comes from server configuration, never from the caller.
- The APPROVED -> DISPATCHING_ISSUE transition is committed before the GitHub call, so a
  second concurrent request is rejected and at most one issue is created.
- A report that contains a configured secret is never published.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db.base import utc_now
from app.models.enums import ApprovalDecision, DispatchStatus, InvestigationStatus
from app.models.investigation import ApprovalRecord, BugReport, GitHubIssueDispatch
from app.repositories.investigation_repository import (
    InvestigationRepository,
    StateTransitionError,
)
from app.tools.github_issue import GitHubIssueTool, IssueResult

logger = logging.getLogger(__name__)


class DispatchNotAllowedError(RuntimeError):
    """The investigation has no valid, current, persisted human approval."""


class DispatchConfigError(RuntimeError):
    """GitHub is not configured on the server. Nothing was changed."""


@dataclass(frozen=True, slots=True)
class DispatchOutcome:
    ok: bool
    already_created: bool = False
    issue_url: str | None = None
    issue_number: int | None = None
    error: str | None = None


async def dispatch_approved_issue(
    *,
    repo: InvestigationRepository,
    investigation_id: uuid.UUID,
    tool: GitHubIssueTool | None,
    owner: str | None,
    repo_name: str | None,
    secrets_to_block: tuple[str, ...] = (),
) -> DispatchOutcome:
    """Create the GitHub issue for an approved investigation, at most once."""
    if tool is None or not owner or not repo_name:
        raise DispatchConfigError("GitHub is not configured on the server.")

    session = repo.session
    investigation = repo.get_by_id(investigation_id)
    if investigation is None:
        raise DispatchNotAllowedError("Investigation not found.")

    if investigation.status == InvestigationStatus.ISSUE_CREATED:
        existing = session.scalar(
            select(GitHubIssueDispatch).where(
                GitHubIssueDispatch.investigation_id == investigation_id
            )
        )
        if existing is not None and existing.dispatch_status == DispatchStatus.SUCCEEDED:
            return DispatchOutcome(
                ok=True,
                already_created=True,
                issue_url=existing.github_issue_url,
                issue_number=existing.github_issue_number,
            )
        raise DispatchNotAllowedError("No successful dispatch record exists.")
    if investigation.status != InvestigationStatus.APPROVED:
        raise DispatchNotAllowedError(
            f"Investigation is {investigation.status!s}; APPROVED is required."
        )

    approval = session.scalar(
        select(ApprovalRecord)
        .where(
            ApprovalRecord.investigation_id == investigation_id,
            ApprovalRecord.decision == ApprovalDecision.APPROVED,
        )
        .order_by(ApprovalRecord.decided_at.desc())
        .limit(1)
    )
    if approval is None:
        raise DispatchNotAllowedError("No persisted human approval exists.")

    report = session.scalar(
        select(BugReport).where(
            BugReport.id == approval.bug_report_id,
            BugReport.investigation_id == investigation_id,
        )
    )
    if report is None:
        raise DispatchNotAllowedError("Approved report not found.")
    if report.report_hash != approval.report_hash or report.version != approval.report_version:
        raise DispatchNotAllowedError("Report changed after approval; approval is stale.")
    latest_version = session.scalar(
        select(func.max(BugReport.version)).where(BugReport.investigation_id == investigation_id)
    )
    if latest_version != approval.report_version:
        raise DispatchNotAllowedError("A newer report exists; the approval is stale.")

    title, body = report.title, report.body
    approval_id = approval.id
    report_hash = report.report_hash
    for secret in secrets_to_block:
        if secret and (secret in title or secret in body):
            raise DispatchNotAllowedError("Report contains a configured secret; not publishing.")

    try:
        dispatch = repo.create_github_dispatch(
            investigation_id=investigation_id,
            approval_record_id=approval_id,
            idempotency_key=f"issue-{investigation_id}-{report_hash[:16]}",
            repository_owner=owner,
            repository_name=repo_name,
        )
        dispatch_id = dispatch.id
        dispatch.dispatch_status = DispatchStatus.IN_PROGRESS
        session.commit()  # lock the transition before any network call
    except (StateTransitionError, IntegrityError) as exc:
        session.rollback()
        raise DispatchNotAllowedError("Dispatch already started or not permitted.") from exc

    try:
        result = await tool.create_issue(owner=owner, repo=repo_name, title=title, body=body)
    except Exception as exc:
        logger.error("GitHub issue call raised %s", type(exc).__name__)
        result = IssueResult(ok=False, error=f"GitHub call failed ({type(exc).__name__}).")

    try:
        record = session.get(GitHubIssueDispatch, dispatch_id)
        if record is None:
            raise RuntimeError("Dispatch record disappeared.")
        if result.ok:
            record.dispatch_status = DispatchStatus.SUCCEEDED
            record.github_issue_url = result.issue_url
            record.github_issue_number = result.issue_number
            record.dispatched_at = utc_now()
            record.error_message = None
            new_status = InvestigationStatus.ISSUE_CREATED
            reason = None
        else:
            error = (result.error or "Unknown error")[:500]
            record.dispatch_status = DispatchStatus.FAILED
            record.error_message = error
            new_status = InvestigationStatus.FAILED
            reason = f"GitHub issue creation failed: {error}"[:500]
        session.flush()  # transition_status() expires the session; persist changes first
        repo.transition_status(
            investigation_id,
            expected_status=InvestigationStatus.DISPATCHING_ISSUE,
            new_status=new_status,
            failure_reason=reason,
        )
        session.commit()
    except Exception:
        session.rollback()
        if result.ok:
            logger.error("GitHub issue was created (%s) but recording it failed", result.issue_url)
        raise

    if result.ok:
        return DispatchOutcome(
            ok=True, issue_url=result.issue_url, issue_number=result.issue_number
        )
    return DispatchOutcome(ok=False, error=result.error)
