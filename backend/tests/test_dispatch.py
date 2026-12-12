"""Tests proving a GitHub issue can only be created from a persisted, current approval."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ApprovalDecision, DispatchStatus, InvestigationStatus
from app.models.investigation import GitHubIssueDispatch
from app.repositories.investigation_repository import InvestigationRepository
from app.security.access_control import generate_capability_token, hash_capability_token
from app.services.dispatch import (
    DispatchConfigError,
    DispatchNotAllowedError,
    DispatchOutcome,
    dispatch_approved_issue,
)
from app.tools.github_issue import GitHubIssueTool, IssueResult

TOKEN = "ghp_TestTokenValue1234567890abcd"
HASH_V1 = "a" * 64


def _setup(
    db_session: Session, *, approve: bool = True, body: str = "## Summary\nVerified failure."
) -> tuple[InvestigationRepository, uuid.UUID, uuid.UUID]:
    repo = InvestigationRepository(db_session)
    inv = repo.create_investigation(
        access_token_hash=hash_capability_token(generate_capability_token()),
        user_prompt="Check POST /api/users",
        target_url="https://api.example.com",
    )
    inv_id, start_status = inv.id, inv.status
    assert repo.transition_status(
        inv_id, expected_status=start_status, new_status=InvestigationStatus.AWAITING_APPROVAL
    )
    report = repo.create_bug_report(
        investigation_id=inv_id,
        version=1,
        title="POST /api/users returns 500",
        body=body,
        verified_findings=[],
        ai_hypotheses=[],
        report_hash=HASH_V1,
    )
    report_id = report.id
    db_session.commit()
    if approve:
        repo.record_approval(
            investigation_id=inv_id,
            bug_report_id=report_id,
            expected_report_hash=HASH_V1,
            decision=ApprovalDecision.APPROVED,
            approver_identifier="tester",
        )
        db_session.commit()
    return repo, inv_id, report_id


def _ok_tool(seen: list[httpx.Request]) -> GitHubIssueTool:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            201, json={"html_url": "https://github.com/acme/demo/issues/7", "number": 7}
        )

    return GitHubIssueTool(token=TOKEN, transport=httpx.MockTransport(handler))


def _dispatch(repo: InvestigationRepository, inv_id: uuid.UUID, tool: Any) -> DispatchOutcome:
    return asyncio.run(
        dispatch_approved_issue(
            repo=repo,
            investigation_id=inv_id,
            tool=tool,
            owner="acme",
            repo_name="demo",
            secrets_to_block=(TOKEN,),
        )
    )


def _status(repo: InvestigationRepository, inv_id: uuid.UUID) -> InvestigationStatus:
    investigation = repo.get_by_id(inv_id)
    assert investigation is not None
    return investigation.status


def test_happy_path_creates_exactly_one_issue(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)
    seen: list[httpx.Request] = []
    outcome = _dispatch(repo, inv_id, _ok_tool(seen))

    assert outcome.ok and not outcome.already_created
    assert outcome.issue_url == "https://github.com/acme/demo/issues/7"
    assert len(seen) == 1
    assert seen[0].url.path == "/repos/acme/demo/issues"
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(seen[0].content)["title"] == "POST /api/users returns 500"
    assert _status(repo, inv_id) == InvestigationStatus.ISSUE_CREATED
    record = db_session.scalar(select(GitHubIssueDispatch))
    assert record is not None
    assert record.dispatch_status == DispatchStatus.SUCCEEDED
    assert (record.repository_owner, record.repository_name) == ("acme", "demo")
    assert record.github_issue_number == 7


def test_no_approval_means_no_github_call(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session, approve=False)
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []
    assert _status(repo, inv_id) == InvestigationStatus.AWAITING_APPROVAL


def test_rejected_investigation_cannot_dispatch(db_session: Session) -> None:
    repo, inv_id, report_id = _setup(db_session, approve=False)
    repo.record_approval(
        investigation_id=inv_id,
        bug_report_id=report_id,
        expected_report_hash=HASH_V1,
        decision=ApprovalDecision.REJECTED,
        approver_identifier="tester",
    )
    db_session.commit()
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []
    assert _status(repo, inv_id) == InvestigationStatus.REJECTED


def test_status_forced_to_approved_without_approval_record_is_refused(
    db_session: Session,
) -> None:
    repo, inv_id, _ = _setup(db_session, approve=False)
    assert repo.transition_status(
        inv_id,
        expected_status=InvestigationStatus.AWAITING_APPROVAL,
        new_status=InvestigationStatus.APPROVED,
    )
    db_session.commit()
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []


def test_second_dispatch_is_idempotent(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)
    seen: list[httpx.Request] = []
    tool = _ok_tool(seen)
    first = _dispatch(repo, inv_id, tool)
    second = _dispatch(repo, inv_id, tool)
    assert first.ok and second.ok and second.already_created
    assert second.issue_url == first.issue_url
    assert len(seen) == 1


def test_dispatch_in_progress_is_rejected(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)
    assert repo.transition_status(
        inv_id,
        expected_status=InvestigationStatus.APPROVED,
        new_status=InvestigationStatus.DISPATCHING_ISSUE,
    )
    db_session.commit()
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []


def test_report_tampered_after_approval_is_refused(db_session: Session) -> None:
    repo, inv_id, report_id = _setup(db_session)
    from app.models.investigation import BugReport

    report = db_session.get(BugReport, report_id)
    assert report is not None
    report.report_hash = "b" * 64
    db_session.commit()
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []
    assert _status(repo, inv_id) == InvestigationStatus.APPROVED


def test_newer_report_version_makes_approval_stale(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)
    repo.create_bug_report(
        investigation_id=inv_id,
        version=2,
        title="Revised",
        body="Revised body",
        verified_findings=[],
        ai_hypotheses=[],
        report_hash="c" * 64,
    )
    db_session.commit()
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []


def test_github_rejection_marks_failed_without_leaking_token(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Bad credentials"})

    tool = GitHubIssueTool(token=TOKEN, transport=httpx.MockTransport(handler))
    outcome = _dispatch(repo, inv_id, tool)
    assert not outcome.ok
    assert TOKEN not in (outcome.error or "")
    investigation = repo.get_by_id(inv_id)
    assert investigation is not None
    assert investigation.status == InvestigationStatus.FAILED
    assert TOKEN not in (investigation.failure_reason or "")
    record = db_session.scalar(select(GitHubIssueDispatch))
    assert record is not None
    assert record.dispatch_status == DispatchStatus.FAILED
    assert TOKEN not in (record.error_message or "")


def test_network_failure_marks_failed(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    tool = GitHubIssueTool(token=TOKEN, transport=httpx.MockTransport(handler))
    outcome = _dispatch(repo, inv_id, tool)
    assert not outcome.ok
    assert _status(repo, inv_id) == InvestigationStatus.FAILED


def test_unexpected_tool_exception_is_contained(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)

    class ExplodingTool:
        async def create_issue(self, **kwargs: Any) -> IssueResult:
            raise RuntimeError("kaboom")

    outcome = _dispatch(repo, inv_id, ExplodingTool())
    assert not outcome.ok
    assert _status(repo, inv_id) == InvestigationStatus.FAILED


def test_missing_github_config_changes_nothing(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session)
    with pytest.raises(DispatchConfigError):
        asyncio.run(
            dispatch_approved_issue(
                repo=repo, investigation_id=inv_id, tool=None, owner=None, repo_name=None
            )
        )
    assert _status(repo, inv_id) == InvestigationStatus.APPROVED


def test_report_containing_the_token_is_never_published(db_session: Session) -> None:
    repo, inv_id, _ = _setup(db_session, body=f"leaked {TOKEN}")
    seen: list[httpx.Request] = []
    with pytest.raises(DispatchNotAllowedError):
        _dispatch(repo, inv_id, _ok_tool(seen))
    assert seen == []
    assert _status(repo, inv_id) == InvestigationStatus.APPROVED
