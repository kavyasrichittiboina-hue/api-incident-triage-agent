"""Initial schema for API Incident Triage Agent.

Revision ID: 20261211_0001
Revises:
Create Date: 2026-12-11 21:55:00+00:00

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261211_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_VARIANT = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("access_token_hash", sa.String(length=64), nullable=False),
        sa.Column("owner_label", sa.String(length=120), nullable=True),
        sa.Column("user_prompt", sa.Text(), nullable=False),
        sa.Column("target_url", sa.String(length=2048), nullable=False),
        sa.Column("openapi_spec_url", sa.String(length=2048), nullable=True),
        sa.Column("openapi_metadata", _JSON_VARIANT, nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "CREATED",
                "PLANNING",
                "INSPECTING_SPEC",
                "PROBING_API",
                "ANALYZING",
                "VERIFYING",
                "GENERATING_REPORT",
                "AWAITING_APPROVAL",
                "APPROVED",
                "REJECTED",
                "DISPATCHING_ISSUE",
                "ISSUE_CREATED",
                "FAILED",
                name="investigationstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("lifecycle_metadata", _JSON_VARIANT, nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigations")),
    )
    op.create_index(
        op.f("ix_investigations_access_token_hash"),
        "investigations",
        ["access_token_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_investigations_created_at"), "investigations", ["created_at"], unique=False
    )
    op.create_index(op.f("ix_investigations_status"), "investigations", ["status"], unique=False)

    op.create_table(
        "investigation_steps",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("step_name", sa.String(length=100), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING",
                "RUNNING",
                "COMPLETED",
                "FAILED",
                "SKIPPED",
                name="stepstatus",
                native_enum=False,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("progress_message", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "step_order >= 1", name=op.f("ck_investigation_steps_step_order_positive")
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_investigation_steps_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigation_steps")),
        sa.UniqueConstraint(
            "investigation_id",
            "step_order",
            name=op.f("uq_investigation_steps_investigation_id_step_order"),
        ),
    )
    op.create_index(
        op.f("ix_investigation_steps_investigation_id"),
        "investigation_steps",
        ["investigation_id"],
        unique=False,
    )

    op.create_table(
        "evidence_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "evidence_type",
            sa.Enum(
                "HTTP_PROBE",
                "OPENAPI_CONTRACT",
                "SCHEMA_DIFF",
                name="evidencetype",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("source_tool", sa.String(length=100), nullable=False),
        sa.Column("evidence_data", _JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_evidence_items_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_items")),
    )
    op.create_index(
        op.f("ix_evidence_items_investigation_id"),
        "evidence_items",
        ["investigation_id"],
        unique=False,
    )

    op.create_table(
        "bug_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("verified_findings", _JSON_VARIANT, nullable=False),
        sa.Column("ai_hypotheses", _JSON_VARIANT, nullable=False),
        sa.Column("report_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name=op.f("ck_bug_reports_version_positive")),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_bug_reports_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bug_reports")),
        sa.UniqueConstraint(
            "investigation_id",
            "report_hash",
            name=op.f("uq_bug_reports_investigation_id_report_hash"),
        ),
        sa.UniqueConstraint(
            "investigation_id", "version", name=op.f("uq_bug_reports_investigation_id_version")
        ),
    )
    op.create_index(
        op.f("ix_bug_reports_investigation_id"), "bug_reports", ["investigation_id"], unique=False
    )

    op.create_table(
        "approval_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bug_report_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("report_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "decision",
            sa.Enum("APPROVED", "REJECTED", name="approvaldecision", native_enum=False, length=24),
            nullable=False,
        ),
        sa.Column("approver_identifier", sa.String(length=200), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "report_version >= 1", name=op.f("ck_approval_records_report_version_positive")
        ),
        sa.ForeignKeyConstraint(
            ["bug_report_id"],
            ["bug_reports.id"],
            name=op.f("fk_approval_records_bug_report_id_bug_reports"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_approval_records_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_records")),
        sa.UniqueConstraint("bug_report_id", name=op.f("uq_approval_records_bug_report_id")),
        sa.UniqueConstraint(
            "investigation_id",
            "report_version",
            name=op.f("uq_approval_records_investigation_id_report_version"),
        ),
    )
    op.create_index(
        op.f("ix_approval_records_investigation_id"),
        "approval_records",
        ["investigation_id"],
        unique=False,
    )

    op.create_table(
        "github_issue_dispatches",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("approval_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "dispatch_status",
            sa.Enum(
                "PENDING",
                "IN_PROGRESS",
                "SUCCEEDED",
                "FAILED",
                name="dispatchstatus",
                native_enum=False,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("repository_owner", sa.String(length=100), nullable=False),
        sa.Column("repository_name", sa.String(length=100), nullable=False),
        sa.Column("github_issue_number", sa.Integer(), nullable=True),
        sa.Column("github_issue_id", sa.BigInteger(), nullable=True),
        sa.Column("github_issue_url", sa.String(length=2048), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["approval_record_id"],
            ["approval_records.id"],
            name=op.f("fk_github_issue_dispatches_approval_record_id_approval_records"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_github_issue_dispatches_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_github_issue_dispatches")),
        sa.UniqueConstraint(
            "approval_record_id", name=op.f("uq_github_issue_dispatches_approval_record_id")
        ),
        sa.UniqueConstraint(
            "idempotency_key", name=op.f("uq_github_issue_dispatches_idempotency_key")
        ),
        sa.UniqueConstraint(
            "investigation_id", name=op.f("uq_github_issue_dispatches_investigation_id")
        ),
    )
    op.create_index(
        op.f("ix_github_issue_dispatches_dispatch_status"),
        "github_issue_dispatches",
        ["dispatch_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_github_issue_dispatches_dispatch_status"), table_name="github_issue_dispatches"
    )
    op.drop_table("github_issue_dispatches")
    op.drop_index(op.f("ix_approval_records_investigation_id"), table_name="approval_records")
    op.drop_table("approval_records")
    op.drop_index(op.f("ix_bug_reports_investigation_id"), table_name="bug_reports")
    op.drop_table("bug_reports")
    op.drop_index(op.f("ix_evidence_items_investigation_id"), table_name="evidence_items")
    op.drop_table("evidence_items")
    op.drop_index(op.f("ix_investigation_steps_investigation_id"), table_name="investigation_steps")
    op.drop_table("investigation_steps")
    op.drop_index(op.f("ix_investigations_status"), table_name="investigations")
    op.drop_index(op.f("ix_investigations_created_at"), table_name="investigations")
    op.drop_index(op.f("ix_investigations_access_token_hash"), table_name="investigations")
    op.drop_table("investigations")
