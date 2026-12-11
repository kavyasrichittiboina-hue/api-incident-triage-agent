"""SQLAlchemy 2.x models for API incident investigations, steps, evidence, reports, and approvals."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import JSONB_VARIANT, Base, utc_now
from app.models.enums import (
    ApprovalDecision,
    DispatchStatus,
    EvidenceType,
    InvestigationStatus,
    StepStatus,
)


class Investigation(Base):
    """Root entity representing a single API incident investigation."""

    __tablename__ = "investigations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    access_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    owner_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    user_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    target_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    openapi_spec_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    openapi_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    status: Mapped[InvestigationStatus] = mapped_column(
        Enum(InvestigationStatus, native_enum=False, length=32),
        nullable=False,
        default=InvestigationStatus.CREATED,
        index=True,
    )
    lifecycle_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    steps: Mapped[list[InvestigationStep]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="InvestigationStep.step_order",
    )
    evidence_items: Mapped[list[Evidence]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="Evidence.created_at",
    )
    bug_reports: Mapped[list[BugReport]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="BugReport.version",
    )
    approval_records: Mapped[list[ApprovalRecord]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="ApprovalRecord.decided_at",
    )
    github_issue_dispatch: Mapped[GitHubIssueDispatch | None] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        uselist=False,
    )


class InvestigationStep(Base):
    """Progress step recorded during an investigation run."""

    __tablename__ = "investigation_steps"
    __table_args__ = (
        UniqueConstraint("investigation_id", "step_order"),
        CheckConstraint("step_order >= 1", name="step_order_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, native_enum=False, length=24),
        nullable=False,
        default=StepStatus.PENDING,
    )
    progress_message: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    investigation: Mapped[Investigation] = relationship(back_populates="steps")


class Evidence(Base):
    """Immutable deterministic evidence collected by investigation tools."""

    __tablename__ = "evidence_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        Enum(EvidenceType, native_enum=False, length=32),
        nullable=False,
    )
    source_tool: Mapped[str] = mapped_column(String(100), nullable=False)
    evidence_data: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    investigation: Mapped[Investigation] = relationship(back_populates="evidence_items")


class BugReport(Base):
    """Structured bug report separating verified findings from AI hypotheses."""

    __tablename__ = "bug_reports"
    __table_args__ = (
        UniqueConstraint("investigation_id", "version"),
        UniqueConstraint("investigation_id", "report_hash"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    verified_findings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
    )
    ai_hypotheses: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
    )
    report_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    investigation: Mapped[Investigation] = relationship(back_populates="bug_reports")
    approval_record: Mapped[ApprovalRecord | None] = relationship(
        back_populates="bug_report",
        uselist=False,
    )


class ApprovalRecord(Base):
    """Immutable human approval or rejection record bound to a specific report version and hash."""

    __tablename__ = "approval_records"
    __table_args__ = (
        UniqueConstraint("bug_report_id"),
        UniqueConstraint("investigation_id", "report_version"),
        CheckConstraint("report_version >= 1", name="report_version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bug_report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bug_reports.id", ondelete="RESTRICT"),
        nullable=False,
    )
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    report_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[ApprovalDecision] = mapped_column(
        Enum(ApprovalDecision, native_enum=False, length=24),
        nullable=False,
    )
    approver_identifier: Mapped[str] = mapped_column(String(200), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    investigation: Mapped[Investigation] = relationship(back_populates="approval_records")
    bug_report: Mapped[BugReport] = relationship(back_populates="approval_record")
    github_issue_dispatch: Mapped[GitHubIssueDispatch | None] = relationship(
        back_populates="approval_record",
        uselist=False,
    )


class GitHubIssueDispatch(Base):
    """Tracks post-approval GitHub issue creation with strict idempotency constraints."""

    __tablename__ = "github_issue_dispatches"
    __table_args__ = (
        UniqueConstraint("investigation_id"),
        UniqueConstraint("approval_record_id"),
        UniqueConstraint("idempotency_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
    )
    approval_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("approval_records.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dispatch_status: Mapped[DispatchStatus] = mapped_column(
        Enum(DispatchStatus, native_enum=False, length=24),
        nullable=False,
        default=DispatchStatus.PENDING,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    repository_owner: Mapped[str] = mapped_column(String(100), nullable=False)
    repository_name: Mapped[str] = mapped_column(String(100), nullable=False)
    github_issue_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    github_issue_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    github_issue_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    investigation: Mapped[Investigation] = relationship(back_populates="github_issue_dispatch")
    approval_record: Mapped[ApprovalRecord] = relationship(back_populates="github_issue_dispatch")
