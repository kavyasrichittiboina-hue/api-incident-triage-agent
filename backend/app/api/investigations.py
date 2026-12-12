"""Investigation API: create, detail, live events (SSE) and human approval."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.agent.gemini_client import GeminiClient
from app.api.deps import get_session, session_factory
from app.api.serializers import investigation_detail
from app.core.config import Settings
from app.models.enums import ApprovalDecision, InvestigationStatus
from app.repositories.investigation_repository import (
    InvestigationRepository,
    StateTransitionError,
)
from app.security.access_control import (
    extract_investigation_token,
    generate_capability_token,
    hash_capability_token,
)
from app.services.dispatch import (
    DispatchConfigError,
    DispatchNotAllowedError,
    DispatchOutcome,
    dispatch_approved_issue,
)
from app.services.pipeline import run_investigation
from app.services.tool_factory import build_tools
from app.tools.github_issue import GitHubIssueTool

router = APIRouter(prefix="/api/investigations", tags=["investigations"])

logger = logging.getLogger(__name__)

_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}$")
_TERMINAL = {"FAILED", "REJECTED", "ISSUE_CREATED"}
_SSE_MAX_SECONDS = 900


class CreateBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    target_base_url: str = Field(max_length=2048)
    openapi_url: str | None = Field(default=None, max_length=2048)
    github_repo: str | None = None  # ignored: the issue repository comes from server config
    allow_post_probes: bool = False
    sample_request_body: dict[str, Any] | None = None

    @field_validator("sample_request_body")
    @classmethod
    def _small_body(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None and len(json.dumps(value)) > 8000:
            raise ValueError("sample_request_body is too large")
        return value

    @field_validator("target_base_url", "openapi_url")
    @classmethod
    def _http_url(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not re.match(r"^https?://[^\s/]+", value):
            raise ValueError("must be an http(s) URL")
        return value

    @field_validator("github_repo")
    @classmethod
    def _repo(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _REPO.match(value):
            raise ValueError("must look like owner/name")
        return value


class ApprovalBody(BaseModel):
    decision: ApprovalDecision
    report_version: int
    report_hash: str = Field(min_length=64, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)


async def run_pipeline_task(settings: Settings, investigation_id: uuid.UUID) -> None:
    """Background task: own session, real tools, never raises."""
    probe, inspector = build_tools(settings)
    key = settings.GEMINI_API_KEY.get_secret_value() if settings.GEMINI_API_KEY else ""
    gemini = GeminiClient(api_key=key, model=settings.GEMINI_MODEL)
    with session_factory()() as session:
        await run_investigation(
            repo=InvestigationRepository(session),
            investigation_id=investigation_id,
            gemini=gemini,
            probe=probe,
            inspector=inspector,
            max_probes=settings.INVESTIGATION_MAX_PROBES,
        )


def _authorized(db: Session, investigation_id: uuid.UUID, token: str) -> Any:
    inv = InvestigationRepository(db).get_authorized(investigation_id, token)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Investigation not found.")
    return inv


@router.post("", status_code=status.HTTP_201_CREATED)
def create_investigation(
    body: CreateBody,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_session),
) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    token = generate_capability_token(settings.INVESTIGATION_TOKEN_BYTES)
    configured_repo = (
        f"{settings.GITHUB_DEFAULT_OWNER}/{settings.GITHUB_DEFAULT_REPO}"
        if settings.GITHUB_DEFAULT_OWNER and settings.GITHUB_DEFAULT_REPO
        else None
    )
    inv = InvestigationRepository(db).create_investigation(
        access_token_hash=hash_capability_token(token),
        user_prompt=body.prompt,
        target_url=body.target_base_url,
        openapi_spec_url=body.openapi_url,
        lifecycle_metadata={
            "github_repo": configured_repo,
            "allow_post_probes": body.allow_post_probes,
            "sample_request_body": body.sample_request_body,
        },
    )
    db.commit()
    background_tasks.add_task(run_pipeline_task, settings, inv.id)
    return {"id": str(inv.id), "status": inv.status.value, "access_token": token}


@router.get("/{investigation_id}")
def get_investigation(
    investigation_id: uuid.UUID,
    token: str = Depends(extract_investigation_token),
    db: Session = Depends(get_session),
) -> dict[str, Any]:
    return investigation_detail(_authorized(db, investigation_id, token))


@router.post("/{investigation_id}/approval")
def decide(
    investigation_id: uuid.UUID,
    body: ApprovalBody,
    request: Request,
    background_tasks: BackgroundTasks,
    token: str = Depends(extract_investigation_token),
    db: Session = Depends(get_session),
) -> dict[str, str]:
    inv = _authorized(db, investigation_id, token)
    if inv.status != InvestigationStatus.AWAITING_APPROVAL:
        raise HTTPException(status.HTTP_409_CONFLICT, "Investigation is not awaiting approval.")
    reports = sorted(inv.bug_reports, key=lambda r: r.version)
    if not reports:
        raise HTTPException(status.HTTP_409_CONFLICT, "No report exists yet.")
    latest = reports[-1]
    if body.report_version != latest.version or body.report_hash != latest.report_hash:
        raise HTTPException(status.HTTP_409_CONFLICT, "The report changed. Review the new version.")
    if body.decision == ApprovalDecision.APPROVED and not any(
        isinstance(f, dict) and f.get("kind", "defect") == "defect"
        for f in latest.verified_findings
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "No defect was verified, so there is nothing to file. Reject this report instead.",
        )
    repo_name = (inv.lifecycle_metadata or {}).get("github_repo")
    if body.decision == ApprovalDecision.APPROVED and not repo_name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No GitHub repository set.")
    try:
        InvestigationRepository(db).record_approval(
            investigation_id=investigation_id,
            bug_report_id=latest.id,
            expected_report_hash=latest.report_hash,
            decision=body.decision,
            approver_identifier=inv.owner_label or "capability-token-holder",
            comment=body.comment,
        )
        db.commit()
    except StateTransitionError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Approval could not be recorded.") from exc
    if body.decision == ApprovalDecision.APPROVED:
        # Approval is persisted first; the dispatch service re-verifies it from the database.
        background_tasks.add_task(run_dispatch_task, request.app.state.settings, investigation_id)
    return {"status": body.decision.value}


def _snapshot(investigation_id: uuid.UUID) -> dict[str, Any] | None:
    with session_factory()() as session:
        repo = InvestigationRepository(session)
        inv = repo.get_by_id(investigation_id)
        if inv is None:
            return None
        return {
            "status": inv.status.value,
            "steps": {
                str(s.id): (s.status.value, s.progress_message)
                for s in repo.list_steps(investigation_id)
            },
            "evidence": [str(e.id) for e in inv.evidence_items],
            "report": bool(inv.bug_reports),
        }


def _event(kind: str, message: str, payload: dict[str, Any] | None = None) -> str:
    data = {
        "type": kind,
        "message": message,
        "timestamp": datetime.now(UTC).isoformat(),
        "payload": payload or {},
    }
    return f"data: {json.dumps(data)}\n\n"


def _diff(prev: dict[str, Any] | None, cur: dict[str, Any]) -> list[str]:
    if prev is None:
        return [_event("status_changed", f"Status: {cur['status']}", {"status": cur["status"]})]
    out: list[str] = []
    if cur["status"] != prev["status"]:
        out.append(_event("status_changed", f"Status: {cur['status']}", {"status": cur["status"]}))
    for step_id, (step_status, message) in cur["steps"].items():
        before = prev["steps"].get(step_id)
        if before is None:
            out.append(_event("step_started", message, {"step_id": step_id}))
        if step_status != "RUNNING" and (before is None or before[0] == "RUNNING"):
            out.append(
                _event("step_finished", message, {"step_id": step_id, "status": step_status})
            )
    for evidence_id in cur["evidence"]:
        if evidence_id not in prev["evidence"]:
            out.append(_event("evidence_added", "Evidence recorded.", {"evidence_id": evidence_id}))
    if cur["report"] and not prev["report"]:
        out.append(_event("report_ready", "Bug report is ready for review."))
    return out


@router.get("/{investigation_id}/events")
async def events(
    investigation_id: uuid.UUID,
    token: str = Depends(extract_investigation_token),
) -> StreamingResponse:
    def check() -> bool:
        with session_factory()() as session:
            return (
                InvestigationRepository(session).get_authorized(investigation_id, token) is not None
            )

    if not await asyncio.to_thread(check):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Investigation not found.")

    async def stream() -> AsyncIterator[str]:
        prev: dict[str, Any] | None = None
        deadline = time.monotonic() + _SSE_MAX_SECONDS
        while time.monotonic() < deadline:
            cur = await asyncio.to_thread(_snapshot, investigation_id)
            if cur is None:
                return
            for chunk in _diff(prev, cur):
                yield chunk
            prev = cur
            if cur["status"] in _TERMINAL:
                return
            yield ": keepalive\n\n"
            await asyncio.sleep(1.0)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _has_access(investigation_id: uuid.UUID, token: str) -> bool:
    with session_factory()() as session:
        return InvestigationRepository(session).get_authorized(investigation_id, token) is not None


async def _run_dispatch(settings: Settings, investigation_id: uuid.UUID) -> DispatchOutcome:
    github_token = settings.GITHUB_TOKEN.get_secret_value() if settings.GITHUB_TOKEN else ""
    tool = GitHubIssueTool(token=github_token) if github_token else None
    secrets = tuple(
        s.get_secret_value() for s in (settings.GITHUB_TOKEN, settings.GEMINI_API_KEY) if s
    )
    with session_factory()() as session:
        return await dispatch_approved_issue(
            repo=InvestigationRepository(session),
            investigation_id=investigation_id,
            tool=tool,
            owner=settings.GITHUB_DEFAULT_OWNER,
            repo_name=settings.GITHUB_DEFAULT_REPO,
            secrets_to_block=secrets,
        )


async def run_dispatch_task(settings: Settings, investigation_id: uuid.UUID) -> None:
    """Background task after an APPROVED decision. Never raises."""
    try:
        await _run_dispatch(settings, investigation_id)
    except (DispatchNotAllowedError, DispatchConfigError) as exc:
        logger.warning("Dispatch not performed: %s", exc)
    except Exception as exc:
        logger.error("Dispatch task failed: %s", type(exc).__name__)


@router.post("/{investigation_id}/dispatch")
async def dispatch(
    investigation_id: uuid.UUID,
    request: Request,
    token: str = Depends(extract_investigation_token),
) -> dict[str, Any]:
    """Manual retry for an approved investigation. Refused unless a valid approval exists."""
    if not await asyncio.to_thread(_has_access, investigation_id, token):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Investigation not found.")
    try:
        outcome = await _run_dispatch(request.app.state.settings, investigation_id)
    except DispatchNotAllowedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except DispatchConfigError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "GitHub is not configured on the server."
        ) from exc
    return {
        "ok": outcome.ok,
        "already_created": outcome.already_created,
        "issue_url": outcome.issue_url,
        "issue_number": outcome.issue_number,
        "error": outcome.error,
    }
