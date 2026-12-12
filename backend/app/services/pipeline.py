"""Pipeline: plan, execute, verify, report, then wait for human approval."""

from __future__ import annotations

import logging
import uuid

from app.agent.executor import InvestigationExecutor
from app.agent.gemini_client import GeminiClient
from app.agent.planner import plan_investigation
from app.agent.reporter import (
    EvidenceItem,
    build_report,
    compute_report_hash,
    render_issue_markdown,
)
from app.models.enums import InvestigationStatus
from app.models.investigation import Investigation
from app.repositories.investigation_repository import (
    InvestigationRepository,
    StateTransitionError,
)
from app.tools.http_probe import HttpProbeTool
from app.tools.openapi_inspector import OpenApiInspectionTool

logger = logging.getLogger(__name__)


class PlanBlockedError(RuntimeError):
    """The plan cannot run as requested. Nothing was sent to the target."""


_TERMINAL = frozenset(
    {
        InvestigationStatus.FAILED,
        InvestigationStatus.REJECTED,
        InvestigationStatus.ISSUE_CREATED,
    }
)


def _load(repo: InvestigationRepository, investigation_id: uuid.UUID) -> Investigation:
    investigation = repo.get_by_id(investigation_id)
    if investigation is None:
        raise LookupError("Investigation not found.")
    return investigation


async def run_investigation(
    *,
    repo: InvestigationRepository,
    investigation_id: uuid.UUID,
    gemini: GeminiClient,
    probe: HttpProbeTool,
    inspector: OpenApiInspectionTool,
    max_probes: int = 20,
) -> InvestigationStatus:
    """Run one investigation to AWAITING_APPROVAL (or FAILED)."""
    investigation = repo.get_by_id(investigation_id)
    if investigation is None:
        raise LookupError("Investigation not found.")
    user_prompt = investigation.user_prompt
    target_url = investigation.target_url
    has_spec = bool(investigation.openapi_spec_url)
    lifecycle = dict(investigation.lifecycle_metadata or {})
    post_allowed = bool(lifecycle.get("allow_post_probes")) and (
        lifecycle.get("sample_request_body") is not None
    )
    allowed_methods = frozenset({"GET", "HEAD", "POST"} if post_allowed else {"GET", "HEAD"})
    current = investigation.status

    def move(new_status: InvestigationStatus) -> None:
        nonlocal current
        if not repo.transition_status(
            investigation_id, expected_status=current, new_status=new_status
        ):
            raise StateTransitionError(f"Could not move from {current} to {new_status}.")
        current = new_status
        repo.session.commit()

    try:
        move(InvestigationStatus.PLANNING)
        plan = await plan_investigation(
            gemini,
            user_prompt=user_prompt,
            target_base_url=target_url,
            has_spec=has_spec,
            allowed_methods=allowed_methods,
        )
        investigation = _load(repo, investigation_id)
        meta = dict(investigation.lifecycle_metadata or {})
        meta["plan"] = plan.model_dump(mode="json")
        investigation.lifecycle_metadata = meta
        repo.session.commit()

        if plan.blocked_reason:
            raise PlanBlockedError(plan.blocked_reason)

        executor = InvestigationExecutor(
            repo=repo,
            investigation_id=investigation_id,
            probe=probe,
            inspector=inspector,
            max_probes=max_probes,
            commit_each_step=True,
        )
        summary = await executor.execute(plan)
        current = summary.final_status
        if current == InvestigationStatus.FAILED:
            return current

        move(InvestigationStatus.VERIFYING)
        investigation = _load(repo, investigation_id)
        items = [
            EvidenceItem(
                id=str(e.id),
                evidence_type=e.evidence_type.value,
                source_tool=e.source_tool,
                data=e.evidence_data,
            )
            for e in sorted(investigation.evidence_items, key=lambda e: e.created_at)
        ]

        move(InvestigationStatus.GENERATING_REPORT)
        draft = await build_report(gemini, user_prompt=user_prompt, items=items)
        report_hash = compute_report_hash(draft)
        repo.create_bug_report(
            investigation_id=investigation_id,
            version=1,
            title=draft.title[:300],
            body=render_issue_markdown(draft),
            verified_findings=[f.model_dump() for f in draft.verified_findings],
            ai_hypotheses=[h.model_dump() for h in draft.hypotheses],
            report_hash=report_hash,
        )
        investigation = _load(repo, investigation_id)
        meta = dict(investigation.lifecycle_metadata or {})
        meta["report"] = draft.model_dump(mode="json")
        investigation.lifecycle_metadata = meta
        repo.session.commit()

        move(InvestigationStatus.AWAITING_APPROVAL)
        return current
    except PlanBlockedError as exc:
        logger.warning("Investigation blocked before probing: %s", exc)
        repo.session.rollback()
        latest = repo.get_by_id(investigation_id)
        if latest is not None and latest.status not in _TERMINAL:
            repo.transition_status(
                investigation_id,
                expected_status=latest.status,
                new_status=InvestigationStatus.FAILED,
                failure_reason=str(exc)[:500],
            )
            repo.session.commit()
        return InvestigationStatus.FAILED
    except Exception as exc:
        logger.error("Investigation pipeline failed: %s", type(exc).__name__)
        repo.session.rollback()
        latest = repo.get_by_id(investigation_id)
        if latest is not None and latest.status not in _TERMINAL:
            repo.transition_status(
                investigation_id,
                expected_status=latest.status,
                new_status=InvestigationStatus.FAILED,
                failure_reason=f"Pipeline failed ({type(exc).__name__}).",
            )
            repo.session.commit()
        return InvestigationStatus.FAILED
