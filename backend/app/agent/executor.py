"""Plan executor: runs validated steps with the real tools and records evidence.

Every URL is built here as target_url + relative path, and the path is re-checked, so the
model can never aim a request at another host. A failing step is marked FAILED and the run
continues. Contract comparison is deterministic code, never LLM output.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.agent.planner import InvestigationPlan, PlanStep
from app.models.enums import InvestigationStatus, StepStatus
from app.repositories.investigation_repository import (
    InvestigationRepository,
    StateTransitionError,
)
from app.services.evidence_recorder import EvidenceRecorder, default_evidence_types
from app.tools.http_probe import OUTCOME_RESPONSE, HttpProbeTool, ProbeRequest
from app.tools.openapi_inspector import (
    OUTCOME_OK,
    OpenApiInspection,
    OpenApiInspectionTool,
    compare_response,
)

logger = logging.getLogger(__name__)

_StepAction = Callable[[], Awaitable[tuple[StepStatus, str]]]


@dataclass(slots=True)
class ExecutionSummary:
    probes_run: int = 0
    steps_failed: int = 0
    steps_skipped: int = 0
    findings: int = 0
    final_status: InvestigationStatus = InvestigationStatus.CREATED


@dataclass(slots=True)
class _ProbeOutcome:
    method: str
    path: str
    url: str
    result: Any


def build_url(target_base_url: str, path: str) -> str:
    """Join the user's target with a relative path; reject anything that could change host."""
    if not path.startswith("/") or path.startswith("//") or "://" in path or "\\" in path:
        raise ValueError("Step path must be a relative path.")
    return target_base_url.rstrip("/") + path


class InvestigationExecutor:
    """Executes one plan for one investigation. Create one instance per run."""

    def __init__(
        self,
        *,
        repo: InvestigationRepository,
        investigation_id: uuid.UUID,
        probe: HttpProbeTool,
        inspector: OpenApiInspectionTool,
        max_probes: int = 20,
        commit_each_step: bool = False,
    ) -> None:
        self._repo = repo
        self._id = investigation_id
        self._probe = probe
        self._inspector = inspector
        self._max_probes = max_probes
        self._commit = commit_each_step
        self._recorder = EvidenceRecorder(
            sink=repo, investigation_id=investigation_id, types=default_evidence_types()
        )
        self._inspections: dict[tuple[str, str], OpenApiInspection] = {}
        self._outcomes: list[_ProbeOutcome] = []
        self._summary = ExecutionSummary()
        self._order = 0
        self._current = InvestigationStatus.CREATED
        self._allow_mutation = False
        self._sample_body: Any = None

    def _checkpoint(self) -> None:
        if self._commit:
            self._repo.session.commit()

    def _advance(self, new_status: InvestigationStatus) -> None:
        moved = self._repo.transition_status(
            self._id, expected_status=self._current, new_status=new_status
        )
        if not moved:
            raise StateTransitionError(
                f"Could not move investigation from {self._current} to {new_status}."
            )
        self._current = new_status
        self._checkpoint()

    async def _guarded(self, name: str, action: _StepAction) -> None:
        self._order += 1
        row = self._repo.add_step(
            investigation_id=self._id,
            step_order=self._order,
            step_name=name[:100],
            progress_message="Running",
            status=StepStatus.RUNNING,
        )
        self._checkpoint()
        try:
            status, message = await action()
        except Exception as exc:  # one bad step must not end the investigation
            logger.warning("Investigation step failed: %s", type(exc).__name__)
            status = StepStatus.FAILED
            message = f"Step failed unexpectedly ({type(exc).__name__})."
        if status == StepStatus.FAILED:
            self._summary.steps_failed += 1
        elif status == StepStatus.SKIPPED:
            self._summary.steps_skipped += 1
        self._repo.complete_step(row, status=status, progress_message=message[:500])
        self._checkpoint()

    async def _inspection(
        self, method: str, path: str, target: str, spec_url: str
    ) -> OpenApiInspection:
        key = (method, path)
        cached = self._inspections.get(key)
        if cached is not None:
            return cached
        inspection = await self._inspector.inspect(
            spec_url=spec_url, method=method, endpoint_url=build_url(target, path)
        )
        self._recorder.record_inspection(inspection)
        self._inspections[key] = inspection
        return inspection

    def _spec_action(self, step: PlanStep, target: str, spec_url: str) -> _StepAction:
        async def action() -> tuple[StepStatus, str]:
            inspection = await self._inspection(step.method, step.path, target, spec_url)
            if inspection.outcome == OUTCOME_OK:
                return StepStatus.COMPLETED, f"Contract found for {step.method} {step.path}."
            return StepStatus.FAILED, f"Spec check: {inspection.outcome}. {inspection.error or ''}"

        return action

    def _probe_action(self, step: PlanStep, target: str) -> _StepAction:
        async def action() -> tuple[StepStatus, str]:
            if self._summary.probes_run >= self._max_probes:
                return StepStatus.SKIPPED, "Probe limit reached."
            is_write = step.method in {"POST", "PUT", "PATCH"}
            if is_write and self._sample_body is None:
                return (
                    StepStatus.SKIPPED,
                    f"{step.method} {step.path} skipped: no sample request body was provided.",
                )
            url = build_url(target, step.path)
            self._summary.probes_run += 1
            result = await self._probe.run(
                ProbeRequest(
                    method=step.method,
                    url=url,
                    headers={"Accept": "application/json"},
                    json_body=self._sample_body if is_write else None,
                    user_authorized_mutation=self._allow_mutation,
                    requested_by_llm=True,
                )
            )
            self._recorder.record_probe(result)
            self._outcomes.append(_ProbeOutcome(step.method, step.path, url, result))
            if result.outcome == OUTCOME_RESPONSE:
                return (
                    StepStatus.COMPLETED,
                    f"{step.method} {step.path} returned HTTP {result.status_code}.",
                )
            return (
                StepStatus.FAILED,
                f"{step.method} {step.path}: {result.outcome}. {result.error or ''}",
            )

        return action

    def _compare_action(self, outcome: _ProbeOutcome, target: str, spec_url: str) -> _StepAction:
        async def action() -> tuple[StepStatus, str]:
            inspection = await self._inspection(outcome.method, outcome.path, target, spec_url)
            if inspection.contract is None:
                return StepStatus.SKIPPED, f"No contract available ({inspection.outcome})."
            result = outcome.result
            comparison = compare_response(
                inspection.contract,
                int(result.status_code),
                result.body_text,
                body_truncated=bool(result.body_truncated),
            )
            self._recorder.record_comparison(
                comparison, method=outcome.method, endpoint_url=outcome.url
            )
            count = len(comparison["findings"])
            self._summary.findings += count
            if count == 0:
                return StepStatus.COMPLETED, "Response conforms to the documented contract."
            return StepStatus.COMPLETED, f"{count} contract finding(s) detected."

        return action

    async def execute(self, plan: InvestigationPlan) -> ExecutionSummary:
        investigation = self._repo.get_by_id(self._id)
        if investigation is None:
            raise LookupError("Investigation not found.")
        target = investigation.target_url
        spec_url = investigation.openapi_spec_url
        meta = dict(investigation.lifecycle_metadata or {})
        self._allow_mutation = bool(meta.get("allow_post_probes"))
        self._sample_body = meta.get("sample_request_body")
        self._current = investigation.status
        try:
            if self._current == InvestigationStatus.CREATED:
                self._advance(InvestigationStatus.PLANNING)

            spec_steps = [s for s in plan.steps if s.tool == "inspect_spec"]
            probe_steps = [s for s in plan.steps if s.tool == "probe"]

            if spec_url and spec_steps:
                self._advance(InvestigationStatus.INSPECTING_SPEC)
                for step in spec_steps:
                    await self._guarded(
                        f"inspect_spec {step.method} {step.path}",
                        self._spec_action(step, target, spec_url),
                    )

            if probe_steps:
                self._advance(InvestigationStatus.PROBING_API)
                for step in probe_steps:
                    await self._guarded(
                        f"probe {step.method} {step.path}", self._probe_action(step, target)
                    )

            self._advance(InvestigationStatus.ANALYZING)
            if spec_url:
                for outcome in self._outcomes:
                    if outcome.result.outcome != OUTCOME_RESPONSE:
                        continue
                    await self._guarded(
                        f"compare {outcome.method} {outcome.path}",
                        self._compare_action(outcome, target, spec_url),
                    )
        except StateTransitionError:
            raise
        except Exception as exc:
            logger.error("Investigation execution aborted: %s", type(exc).__name__)
            self._repo.transition_status(
                self._id,
                expected_status=self._current,
                new_status=InvestigationStatus.FAILED,
                failure_reason=f"Execution aborted ({type(exc).__name__}).",
            )
            self._current = InvestigationStatus.FAILED
            self._checkpoint()
        self._summary.final_status = self._current
        return self._summary
