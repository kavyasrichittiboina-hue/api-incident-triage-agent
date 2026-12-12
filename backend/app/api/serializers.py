"""Maps database rows to the JSON shape the frontend expects."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.models.investigation import Investigation


def _iso(value: datetime) -> str:
    """ISO string that always carries a timezone (SQLite returns naive UTC)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def evidence_view(evidence_type: str, data: dict[str, Any]) -> dict[str, Any]:
    """Add the field names the UI reads, without changing stored evidence."""
    if evidence_type != "HTTP_PROBE":
        return data
    view = dict(data)
    view.setdefault("url", data.get("final_url") or data.get("requested_url"))
    view.setdefault("duration_ms", data.get("elapsed_ms"))
    view.setdefault("headers", data.get("response_headers"))
    return view


def _value(obj: Any, name: str) -> Any:
    raw = getattr(obj, name, None)
    return getattr(raw, "value", raw)


def investigation_detail(inv: Investigation) -> dict[str, Any]:
    meta: dict[str, Any] = dict(inv.lifecycle_metadata or {})
    reports = sorted(inv.bug_reports, key=lambda r: r.version)
    latest = reports[-1] if reports else None
    draft = meta.get("report")
    draft = draft if isinstance(draft, dict) else {}

    report: dict[str, Any] | None = None
    issue_draft: dict[str, Any] | None = None
    if latest is not None:
        report = {
            "version": latest.version,
            "report_hash": latest.report_hash,
            "title": latest.title,
            "summary": draft.get("summary", ""),
            "severity": draft.get("severity"),
            "reproduction_steps": draft.get("reproduction_steps", []),
            "expected_behavior": draft.get("expected_behavior", ""),
            "actual_behavior": draft.get("actual_behavior", ""),
            "verified_findings": latest.verified_findings,
            "defect_detected": any(
                isinstance(f, dict) and f.get("kind", "defect") == "defect"
                for f in latest.verified_findings
            ),
            "hypotheses": latest.ai_hypotheses,
            "next_steps": draft.get("next_steps", []),
        }
        issue_draft = {
            "title": latest.title,
            "body_markdown": latest.body,
            "repo": meta.get("github_repo"),
        }

    dispatch = inv.github_issue_dispatch
    dispatch_json: dict[str, Any] | None = None
    if dispatch is not None:
        dispatch_json = {
            "status": _value(dispatch, "dispatch_status"),
            "error": getattr(dispatch, "error_message", None),
            "issue_url": getattr(dispatch, "github_issue_url", None),
            "issue_number": getattr(dispatch, "github_issue_number", None),
        }

    return {
        "id": str(inv.id),
        "title": latest.title if latest else inv.user_prompt[:60],
        "prompt": inv.user_prompt,
        "target_base_url": inv.target_url,
        "openapi_url": inv.openapi_spec_url,
        "status": inv.status.value,
        "failure_reason": inv.failure_reason,
        "severity": report["severity"] if report else None,
        "created_at": _iso(inv.created_at),
        "updated_at": _iso(inv.updated_at),
        "plan": meta.get("plan"),
        "steps": [
            {
                "id": str(s.id),
                "step_order": s.step_order,
                "step_name": s.step_name,
                "status": s.status.value,
                "progress_message": s.progress_message,
                "started_at": _iso(s.started_at) if s.started_at else None,
                "completed_at": _iso(s.completed_at) if s.completed_at else None,
            }
            for s in sorted(inv.steps, key=lambda s: s.step_order)
        ],
        "evidence": [
            {
                "id": str(e.id),
                "evidence_type": e.evidence_type.value,
                "source_tool": e.source_tool,
                "created_at": _iso(e.created_at),
                "evidence_data": evidence_view(e.evidence_type.value, e.evidence_data),
            }
            for e in sorted(inv.evidence_items, key=lambda e: e.created_at)
        ],
        "report": report,
        "issue_draft": issue_draft,
        "dispatch": dispatch_json,
    }
