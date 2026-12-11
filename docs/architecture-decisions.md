# Architecture Decisions — API Incident Triage Agent

This document records the foundational architecture and technology decisions made in **Milestone 1** for the API Incident Triage Agent (Edvinci AI Hackathon 2026 — PS-04).

---

## ADR-001: Modular Monolith Backend Over Microservices

- **Status:** Accepted
- **Context:** The project must be delivered reliably within a hackathon build window while maintaining clean boundaries between API routing, agent orchestration, security validation, persistence, and GitHub integration.
- **Decision:** Build the backend as a **single FastAPI modular monolith** with strict package boundaries (`api/`, `core/`, `schemas/`, `models/`, `repositories/`, `agent/`, `tools/`, `services/`, `integrations/`, `security/`).
- **Consequences:**
  - *Positive:* Single deployment unit (Render), zero inter-service RPC overhead, simple transactional consistency with PostgreSQL, easy local debugging and Pytest integration testing.
  - *Negative:* Compute-heavy or long-running probes share the API process; mitigated via async I/O (`HTTPX` + `asyncio`) and strict per-probe/per-investigation budgets.
  - *Avoided Complexity:* No Redis, Kafka, Celery, or Kubernetes.

---

## ADR-002: Lightweight State-Machine Orchestrator With Extensibility for LangGraph

- **Status:** Accepted
- **Context:** The agent follows a deterministic task-completion workflow (Plan -> Inspect Spec -> Probe -> Analyze -> Verify -> Report -> Human Approval -> GitHub Issue). Heavy graph frameworks can obscure control flow and complicate verification gates early on.
- **Decision:** Implement a **lightweight, explicit Python state-machine orchestrator** paired with **Gemini API tool/function calling** behind an internal orchestrator interface. Keep state objects and tool contracts decoupled so LangGraph can be introduced later if branching or checkpointing requirements outgrow the custom state machine.
- **Consequences:**
  - *Positive:* Full visibility into state transitions, deterministic pause at `AWAITING_APPROVAL`, straightforward unit testing without framework lock-in.
  - *Negative:* Complex multi-agent loops would require manual state additions unless migrated to LangGraph later.

---

## ADR-003: Gemini API as Initial LLM Provider

- **Status:** Accepted
- **Context:** The agent needs structured planning, function/tool calling, and failure reasoning over OpenAPI diffs and HTTP responses.
- **Decision:** Use the **Gemini API** behind an abstract LLM provider interface in `app/agent/`.
- **Consequences:**
  - *Positive:* Strong structured output and function-calling support; clean adapter boundary prevents vendor lock-in across prompts and domain services.
  - *Constraint:* The LLM is strictly isolated from direct network or GitHub execution and must operate only on sanitized evidence.

---

## ADR-004: Strict Separation Between Verified Evidence and AI Hypotheses

- **Status:** Accepted
- **Context:** LLMs can hallucinate HTTP status codes, JSON fields, or reproduction outcomes if allowed to summarize freely without grounding checks.
- **Decision:** Introduce a dedicated **Evidence Verification** step and schema separation (`verified_evidence` vs. `ai_hypothesis`). All HTTP responses and OpenAPI mismatches are recorded directly by deterministic tools (`tools/`), and a verifier validates that report claims cite recorded evidence IDs.
- **Consequences:**
  - *Positive:* Engineers can trust reproduced status codes, payloads, and spec diffs while still benefiting from AI root-cause reasoning.
  - *Negative:* Slightly stricter schema and verification overhead before report generation.

---

## ADR-005: PostgreSQL + SQLAlchemy 2.x + Alembic for Persistence

- **Status:** Accepted
- **Context:** Investigation states, evidence artifacts, bug reports, and human approval audit records must survive process restarts and support safe human-in-the-loop pause/resume.
- **Decision:** Use **PostgreSQL** with **SQLAlchemy 2.x** (typed ORM + repository pattern) and **Alembic** for schema migrations.
- **Consequences:**
  - *Positive:* ACID transactions for approval-to-issue state transitions, structured JSONB storage for variable OpenAPI/HTTP evidence payloads, and clean migration history.

---

## ADR-006: REST + Server-Sent Events (SSE) for Frontend Communication

- **Status:** Accepted
- **Context:** Investigations take several seconds across multiple HTTP probes and LLM steps, so the UI needs live progress updates without unnecessary bidirectional socket complexity.
- **Decision:** Use **REST** for commands/queries (creating investigations, reading reports, submitting approvals) and **Server-Sent Events (SSE)** for streaming live investigation progress from FastAPI to the React frontend.
- **Consequences:**
  - *Positive:* Standard HTTP semantics, native browser `EventSource` / fetch-stream support, simpler CORS and proxy behavior across Vercel and Render than WebSockets.
  - *Negative:* Unidirectional server-to-client stream (sufficient because user actions like approval are explicit REST POST requests).

---

## ADR-007: Backend-Enforced Human Approval Gate for GitHub Issues

- **Status:** Accepted
- **Context:** Autonomous external actions (opening public/private GitHub issues) risk spam, inaccurate bug reports, or prompt-injection abuse if triggered automatically.
- **Decision:** Enforce the human approval gate in the **backend service and persistence layer**. The GitHub REST integration (`integrations/`) accepts only an approved investigation with a matching `report_hash` and persisted `ApprovalRecord`.
- **Consequences:**
  - *Positive:* Even if the LLM or frontend malfunctions, no GitHub issue can be created without a recorded backend approval transition.

---

## ADR-008: Built-In SSRF Protection and Bounded HTTPX Probing

- **Status:** Accepted
- **Context:** Accepting user-supplied API URLs and OpenAPI spec URLs creates an inherent Server-Side Request Forgery (SSRF) and resource-exhaustion risk.
- **Decision:** Route all outbound target/spec HTTPX calls through `app/security/` to validate schemes, check optional domain allowlists, resolve DNS and block private/loopback/link-local/metadata IP ranges (including across redirect hops), and enforce strict timeouts, payload caps, and bounded retries.
- **Consequences:**
  - *Positive:* Protects host infrastructure and cloud metadata endpoints by default.
  - *Note:* Local testing against intentionally local mock servers must be handled via FastAPI/HTTPX test transports or explicit, opt-in non-production configuration (`ALLOW_PRIVATE_NETWORK_TARGETS`), never enabled by default.

---

## ADR-009: React + TypeScript + Vite + Tailwind CSS Frontend (Vercel)

- **Status:** Accepted
- **Context:** Needs rapid UI iteration for structured timelines, diff/evidence viewers, and approval workflows.
- **Decision:** Build the frontend using React, TypeScript, Vite, and Tailwind CSS, deployed to Vercel, communicating exclusively with the FastAPI backend.
- **Consequences:**
  - *Positive:* Fast build/dev experience, strong type safety aligned with backend Pydantic schemas, clean static deployment on Vercel.
