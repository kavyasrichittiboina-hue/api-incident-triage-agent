"""Tests for SQLAlchemy models, constraints, repository safety, and Alembic script."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.models.enums import (
    ApprovalDecision,
    EvidenceType,
    InvestigationStatus,
    StepStatus,
)
from app.repositories.investigation_repository import (
    InvestigationRepository,
    StateTransitionError,
)
from app.security.access_control import generate_capability_token, hash_capability_token


def test_investigation_repository_lifecycle_and_access_control(db_session: Session) -> None:
    repo = InvestigationRepository(db_session)
    raw_token = generate_capability_token()
    token_hash = hash_capability_token(raw_token)

    inv = repo.create_investigation(
        access_token_hash=token_hash,
        owner_label="dev-user",
        user_prompt="POST /v1/orders fails with 500 on empty discount_code",
        target_url="https://api.example.com/v1/orders",
    )
    db_session.commit()

    # Raw token is not stored; authorization succeeds only with matching raw token.
    assert inv.access_token_hash == token_hash
    assert raw_token not in inv.access_token_hash
    assert repo.get_authorized(inv.id, raw_token) is not None
    assert repo.get_authorized(inv.id, "wrong-token") is None

    # Record steps, evidence, and bug report with separated verified findings & AI hypotheses.
    repo.add_step(
        investigation_id=inv.id,
        step_order=1,
        step_name="PLANNING",
        progress_message="Planned probe checks.",
        status=StepStatus.COMPLETED,
    )
    repo.add_evidence(
        investigation_id=inv.id,
        evidence_type=EvidenceType.HTTP_PROBE,
        source_tool="httpx_probe",
        evidence_data={"status_code": 500, "path": "/v1/orders"},
    )
    report = repo.create_bug_report(
        investigation_id=inv.id,
        version=1,
        title="Orders endpoint returns 500 on empty discount_code",
        body="Verified evidence attached.",
        verified_findings=[{"status_code": 500}],
        ai_hypotheses=[{"hypothesis": "Null dereference on discount lookup"}],
        report_hash="a" * 64,
    )
    db_session.commit()

    # Cannot approve before AWAITING_APPROVAL.
    with pytest.raises(StateTransitionError, match="AWAITING_APPROVAL"):
        repo.record_approval(
            investigation_id=inv.id,
            bug_report_id=report.id,
            expected_report_hash="a" * 64,
            decision=ApprovalDecision.APPROVED,
            approver_identifier="reviewer@example.com",
        )
    db_session.rollback()

    # Atomic state transition succeeds once and fails on stale expected_status.
    assert (
        repo.transition_status(
            inv.id,
            expected_status=InvestigationStatus.CREATED,
            new_status=InvestigationStatus.AWAITING_APPROVAL,
        )
        is True
    )
    assert (
        repo.transition_status(
            inv.id,
            expected_status=InvestigationStatus.CREATED,
            new_status=InvestigationStatus.PLANNING,
        )
        is False
    )

    # Stale report hash is rejected.
    with pytest.raises(StateTransitionError, match="hash mismatch"):
        repo.record_approval(
            investigation_id=inv.id,
            bug_report_id=report.id,
            expected_report_hash="b" * 64,
            decision=ApprovalDecision.APPROVED,
            approver_identifier="reviewer@example.com",
        )

    # Matching hash transitions to APPROVED and creates ApprovalRecord.
    approval = repo.record_approval(
        investigation_id=inv.id,
        bug_report_id=report.id,
        expected_report_hash="a" * 64,
        decision=ApprovalDecision.APPROVED,
        approver_identifier="reviewer@example.com",
    )
    db_session.commit()

    # Dispatch succeeds once and rejects duplicate concurrent dispatch attempts.
    dispatch = repo.create_github_dispatch(
        investigation_id=inv.id,
        approval_record_id=approval.id,
        idempotency_key=f"inv-{inv.id}-v1",
        repository_owner="example-org",
        repository_name="orders-api",
    )
    db_session.commit()
    assert dispatch.repository_owner == "example-org"

    with pytest.raises(StateTransitionError, match="APPROVED status"):
        repo.create_github_dispatch(
            investigation_id=inv.id,
            approval_record_id=approval.id,
            idempotency_key=f"inv-{inv.id}-v1-dup",
            repository_owner="example-org",
            repository_name="orders-api",
        )


def test_unique_constraints_prevent_duplicate_report_versions(db_session: Session) -> None:
    repo = InvestigationRepository(db_session)
    inv = repo.create_investigation(
        access_token_hash=hash_capability_token(generate_capability_token()),
        user_prompt="Check /v1/health",
        target_url="https://api.example.com/v1/health",
    )
    repo.create_bug_report(
        investigation_id=inv.id,
        version=1,
        title="Report v1",
        body="Body",
        verified_findings=[],
        ai_hypotheses=[],
        report_hash="c" * 64,
    )
    db_session.commit()

    with pytest.raises(IntegrityError):
        repo.create_bug_report(
            investigation_id=inv.id,
            version=1,
            title="Duplicate v1",
            body="Body",
            verified_findings=[],
            ai_hypotheses=[],
            report_hash="d" * 64,
        )
    db_session.rollback()


def test_alembic_initial_migration_upgrade_and_downgrade_on_sqlite(tmp_path: Path) -> None:
    """Validate Alembic migration upgrade/downgrade script against a temporary SQLite DB."""
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_smoke.db"

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_file}")

    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
