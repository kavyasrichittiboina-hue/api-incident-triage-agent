# System Architecture — API Incident Triage Agent

> **Scope Note:** This document defines the target architecture for **API Incident Triage Agent** (Edvinci AI Hackathon 2026 — PS-04). All runtime components described here are architectural specifications to be implemented in subsequent milestones.

---

## 1. System Architecture Overview

API Incident Triage Agent uses a **modular monolith** backend built with FastAPI and a **Single-Page Application (SPA)** frontend built with React, TypeScript, Vite, and Tailwind CSS.

The system is designed around **task completion** rather than free-form chat:
- Every user request enters a deterministic, persisted **investigation state machine**.
- Tool executions (OpenAPI inspection and HTTPX endpoint probing) pass through a strict **security boundary** before any outbound network call occurs.
- The LLM (Gemini API) assists with planning, tool-call selection, failure analysis, and report drafting, while a deterministic **verification layer** ensures every reported failure is backed by recorded evidence.
- External side effects (creating a GitHub issue) are gated behind a **backend-enforced human approval step**.

### High-Level Architecture Diagram

```mermaid
flowchart LR
    User["Engineer / User"] --> FE["Frontend SPA (React, Vite, Tailwind)"]

    FE -- "REST (JSON)" --> API["FastAPI API Layer"]
    API -- "SSE Stream" --> FE

    subgraph Backend["Backend Modular Monolith (FastAPI)"]
        API --> SEC["Security Boundary (URL, SSRF, Redaction)"]
        API --> SVC["Application Services (Investigation, Report, Approval)"]
        SVC --> AGENT["Agent Orchestrator (State Machine)"]

        AGENT --> LLM["Gemini API Adapter (Tool Calling)"]
        AGENT --> TOOLS["Tool Layer (HTTPX Runner, OpenAPI Inspector)"]
        AGENT --> VERIFY["Evidence Verification Engine"]

        TOOLS --> SEC
        SVC --> REPO["Repositories (SQLAlchemy 2.x)"]
        SVC --> GH_INT["GitHub REST Integration"]
    end

    REPO --> DB[("PostgreSQL Database")]
    SEC -- "Bounded HTTPS/HTTP Probes" --> TARGET["Authorized Target API & OpenAPI Spec"]
    GH_INT -- "Only After Persisted Approval" --> GITHUB["GitHub REST API"]
```

---

## 2. Component Responsibilities

### 2.1 Frontend (`frontend/`)
- **Incident Intake UI:** Collects the natural-language incident description, target base URL, optional OpenAPI spec URL/content, and target GitHub repository reference.
- **Live Investigation Stream (SSE):** Subscribes to server-sent events to show plan generation, active HTTP probes, schema comparisons, verification checks, and state transitions.
- **Evidence & Hypothesis Inspector:** Renders raw probe responses (status codes, latency, sanitized headers/body snippets) separately from AI-generated root-cause hypotheses.
- **Approval Console:** Displays the generated bug report draft and provides explicit `Approve` / `Request Changes` / `Reject` actions.

### 2.2 Backend Modular Monolith (`backend/app/`)
- **`api/` (API Routes):** Exposes REST endpoints (create investigation, fetch investigation state/evidence, submit approval decision, trigger approved GitHub issue creation) and SSE event endpoints. Contains no business logic.
- **`core/` (Core Configuration):** Centralizes typed settings via Pydantic Settings, startup/shutdown lifecycle hooks, and structured logging with automatic secret/header redaction.
- **`schemas/` (Pydantic Contracts):** Defines strict input/output DTOs, agent tool schemas, evidence records, structured bug report schemas, and approval payloads.
- **`models/` & `repositories/` (Persistence):** SQLAlchemy 2.x ORM models and repository interfaces backed by PostgreSQL and managed via Alembic migrations. Persists investigations, plans, raw evidence artifacts, reports, and approval audit trails.
- **`agent/` (Orchestration, LLM & Verification):**
  - **State-Machine Orchestrator:** Drives the investigation lifecycle across explicit states and emits progress events. Designed behind an interface so it can later wrap or swap in LangGraph if multi-branch workflows demand it.
  - **LLM Adapter (Gemini API):** Translates prompts, OpenAPI context, and collected evidence into structured plans, tool calls, and failure analyses.
  - **Evidence Verifier:** Cross-checks LLM conclusions against stored tool outputs, flags unsupported claims, and enforces separation between `verified_evidence` and `ai_hypothesis`.
- **`tools/` (Deterministic Execution Tools):**
  - **OpenAPI Inspector:** Parses OpenAPI 3.x/Swagger specifications, extracts endpoint contracts, expected status codes, request/response schemas, and parameters.
  - **HTTPX Probe Runner:** Executes bounded HTTP requests against target endpoints, captures status codes, response schemas/bodies, timings, and comparison diffs.
- **`services/` (Domain Workflows):** Coordinates investigation creation, report assembly, approval state transitions, and gated GitHub dispatch.
- **`integrations/` (GitHub REST Client):** Creates issues via the GitHub REST API using structured markdown generated from approved reports.
- **`security/` (Security Guardrails):** Validates target URLs, resolves hostnames to prevent DNS-rebinding/SSRF into private or loopback networks, enforces timeouts/redirects/size caps, and redacts sensitive headers/tokens before persistence or logging.

---

## 3. Data Flow

1. **Submission:** User submits an incident prompt (e.g., *"POST /v1/orders returns 500 when discount_code is empty; spec says 400"*) and optional OpenAPI spec reference via the frontend.
2. **Initialization:** `api/` validates input via `schemas/`, persists a new `Investigation` record (`CREATED`), and starts orchestration.
3. **Planning:** The orchestrator asks the Gemini adapter to propose an investigation plan (which endpoints to inspect, which OpenAPI operations to compare, and what edge-case payloads to probe).
4. **Target Validation:** Every target URL and spec URL passes through `security/` (scheme check, allowlist/authorization check, DNS resolution + private IP block) before any network I/O.
5. **Tool Execution & Evidence Capture:**
   - OpenAPI Inspector parses expected endpoint contracts.
   - HTTPX Probe Runner executes bounded requests and records immutable `EvidenceItem` rows (request method/path, sanitized headers, status code, response body excerpt, schema validation diff, latency).
6. **Analysis & Verification:**
   - Gemini analyzes the failure using only the collected `EvidenceItem` records and OpenAPI contract diff.
   - The Verification Engine checks that every cited status code, field mismatch, and reproduction step maps directly to a persisted `EvidenceItem`. Unverified statements are either stripped or explicitly tagged as unverified hypotheses.
7. **Report Generation & Pause:** A structured `BugReport` is persisted and the investigation transitions to `AWAITING_APPROVAL`. An SSE event notifies the UI.
8. **Human Approval & Issue Creation:** The user reviews the report and submits an explicit approval decision. Only after the backend records `APPROVED` in PostgreSQL does `services/` invoke `integrations/` (GitHub REST API) to open the issue, transitioning the investigation to `ISSUE_CREATED`.

---

## 4. Agent Investigation Lifecycle

The orchestrator operates as an explicit finite state machine. No state transition may bypass verification or human approval.

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> PLANNING: "Start investigation"
    PLANNING --> INSPECTING_SPEC: "Plan ready (spec provided)"
    PLANNING --> PROBING_API: "Plan ready (no spec)"
    INSPECTING_SPEC --> PROBING_API: "Contracts extracted"
    PROBING_API --> ANALYZING: "Bounded probes complete"
    ANALYZING --> VERIFYING: "Draft analysis produced"
    VERIFYING --> PROBING_API: "Insufficient evidence (bounded re-probe)"
    VERIFYING --> GENERATING_REPORT: "Claims grounded in evidence"
    GENERATING_REPORT --> AWAITING_APPROVAL: "Structured report persisted"
    AWAITING_APPROVAL --> APPROVED: "Human approves"
    AWAITING_APPROVAL --> REJECTED: "Human rejects"
    APPROVED --> ISSUE_CREATED: "GitHub issue published"
    CREATED --> FAILED: "Validation / unrecoverable error"
    PLANNING --> FAILED: "Unrecoverable error"
    INSPECTING_SPEC --> FAILED: "Spec / security error"
    PROBING_API --> FAILED: "Security / target error"
    ANALYZING --> FAILED: "LLM / system error"
    APPROVED --> FAILED: "GitHub API error"
    ISSUE_CREATED --> [*]
    REJECTED --> [*]
    FAILED --> [*]
```

### Evidence vs. Hypothesis Contract
Every generated bug report enforces two distinct top-level sections:
- **Verified Evidence (Deterministic):** Exact HTTP method, target path, timestamp, observed HTTP status, OpenAPI expected status/schema, schema diff, and sanitized response excerpts directly observed by `tools/`.
- **AI-Generated Analysis (Advisory):** Root-cause hypothesis, suspected component/code path, and suggested remediation produced by the LLM, explicitly labeled as AI analysis.

---

## 5. Tool Integration Boundaries

| Boundary | Allowed Caller | Constraints | Forbidden Actions |
| --- | --- | --- | --- |
| **Gemini LLM Adapter** | `agent/` orchestrator only | Receives sanitized evidence and OpenAPI excerpts; outputs structured JSON plans, tool requests, or analyses | Cannot make network calls directly; cannot fabricate HTTP responses or mutate DB state |
| **HTTPX Probe Runner** | `agent/` via tool dispatcher | Must pass `security/` SSRF check on every request and redirect hop; bounded timeouts, retries, and response size | Cannot access internal/private IPs; cannot follow unrestricted redirects; cannot log auth headers |
| **OpenAPI Inspector** | `agent/` via tool dispatcher | Parses YAML/JSON specs with strict size limits; remote spec URLs pass SSRF validation | Cannot execute arbitrary code or resolve external `$ref` to private networks |
| **GitHub REST Client** | `services/` approval service only | Requires persisted `ApprovalRecord` with `status == APPROVED` and non-expired report hash | Never callable directly by the LLM or agent loop; never auto-triggered |

---

## 6. Human Approval Flow

1. **Report Readiness:** Once verification succeeds, the backend hashes the finalized `BugReport` payload (`report_hash`), persists it, and sets the investigation status to `AWAITING_APPROVAL`.
2. **Review Presentation:** The frontend renders the report preview, showing all verified HTTP evidence separately from AI hypotheses, along with the target GitHub `owner/repo` and issue title/body preview.
3. **Explicit Decision Endpoint:** The user clicks **Approve & Create Issue** (or **Reject**). The frontend sends `POST /api/v1/investigations/{id}/approval` with `{ "decision": "approve", "report_hash": "...", "edited_title": "...", "edited_body": "..." }`.
4. **Backend Enforcement:**
   - The backend verifies the investigation is in `AWAITING_APPROVAL`.
   - It verifies `report_hash` matches the currently persisted report (preventing stale approvals).
   - It records an immutable `ApprovalRecord` (timestamp, decision, hash, optional user edits).
   - Only inside the post-approval service path is the GitHub REST client permitted to run.
5. **Failure & Idempotency:** If GitHub issue creation fails transiently, the approval remains recorded so the user can retry dispatch without re-running probes, and an idempotency check prevents duplicate issues if one is already linked.

---

## 7. Security Boundaries

All security controls are enforced in the backend (`app/security/` and `app/core/`):

1. **Zero Frontend Secrets:** `GEMINI_API_KEY`, `GITHUB_TOKEN`, and database credentials reside exclusively in backend environment variables. The frontend receives only `VITE_API_BASE_URL` and sanitized API payloads.
2. **Target URL Validation & Authorization:**
   - Only `http` and `https` schemes are permitted (configurable to `https`-only in production).
   - Optional domain allowlist (`ALLOWED_TARGET_DOMAINS`) restricts probing to authorized hosts.
3. **SSRF Protection:**
   - Before opening a socket, hostnames are resolved via DNS and every resolved IP is checked against loopback (`127.0.0.0/8`, `::1`), private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`), link-local/cloud metadata (`169.254.0.0/16`, `fe80::/10`), multicast, and unspecified ranges.
   - Redirects are disabled or manually re-validated per hop against the same SSRF rules.
4. **Resource & Network Guardrails:**
   - Strict connect timeout (`HTTP_PROBE_CONNECT_TIMEOUT_SECONDS`) and total request timeout (`HTTP_PROBE_TIMEOUT_SECONDS`).
   - Bounded redirect count (`HTTP_PROBE_MAX_REDIRECTS`, e.g., 2–3 max).
   - Bounded response body read size (`HTTP_PROBE_MAX_RESPONSE_BYTES`) and request payload size limit to prevent memory exhaustion.
   - Bounded retries (`HTTP_PROBE_MAX_RETRIES`) applied only to safe/idempotent probes or transient transport errors, with a per-investigation probe budget.
5. **Human-Gated External Writes:** GitHub issue creation cannot be triggered by prompt injection or autonomous agent tool calls; it requires an explicit backend-verified approval transition.
6. **Secret & PII Hygiene:**
   - Outbound probe logs, stored `EvidenceItem` records, SSE events, and LLM prompts strip/redact sensitive headers (`Authorization`, `Cookie`, `Set-Cookie`, `X-API-Key`, etc.) and token-like patterns.
   - Exception handlers never return raw stack traces or environment configuration to clients.
