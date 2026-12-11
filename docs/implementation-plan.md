# Implementation Plan & Milestone Checklist

This plan outlines the phased delivery of **API Incident Triage Agent** from repository foundation through end-to-end deployment.

---

## Milestone 1 — Architecture & Repository Foundation (Current)

- [x] Verify sibling isolation from any legacy project (zero code reuse)
- [x] Create independent `api-incident-triage-agent/` repository directory
- [x] Initialize fresh Git repository (`git init`)
- [x] Establish modular monolith directory layout (`backend/`, `frontend/`, `docs/`)
- [x] Write project `README.md`, `.gitignore`, and `.env.example`
- [x] Document system architecture, data flow, lifecycle, approval gate, security boundaries, and Mermaid diagram (`docs/architecture.md`)
- [x] Document architecture decision records (`docs/architecture-decisions.md`)
- [x] Define phased implementation checklist (`docs/implementation-plan.md`)

> **Gate:** Stop here for mentor/architecture review before beginning Milestone 2.

---

## Milestone 2 — Backend Core, Security Layer & Database Foundation

- [ ] Initialize Python 3.11+ project metadata (`pyproject.toml` / dependencies) in `backend/`
- [ ] Implement `app/core/` configuration (`pydantic-settings`), structured logging, and secret-redaction filter
- [ ] Implement `app/security/` URL validator, DNS/IP SSRF guard, redirect validator, and header sanitizer
- [ ] Define `app/models/` SQLAlchemy 2.x models (`Investigation`, `InvestigationStep`, `EvidenceItem`, `BugReport`, `ApprovalRecord`)
- [ ] Configure Alembic and create initial database migration
- [ ] Implement `app/repositories/` CRUD & state-update abstractions
- [ ] Add unit tests in `backend/tests/` for SSRF protection, secret redaction, and repository behavior

---

## Milestone 3 — Deterministic Tools (OpenAPI Inspector & HTTPX Runner)

- [ ] Implement `app/schemas/` contracts for OpenAPI operations, probe requests, evidence items, and comparison diffs
- [ ] Implement OpenAPI specification loader & parser in `app/tools/` (with size limits and SSRF-safe remote fetch)
- [ ] Implement bounded HTTPX endpoint probe runner in `app/tools/` (timeouts, max redirects, max response bytes, bounded retries)
- [ ] Implement deterministic expected-vs-actual comparison (status codes, content-type, schema structure)
- [ ] Add Pytest + HTTPX mock-transport tests covering timeouts, redirect blocking, schema mismatches, and header redaction

---

## Milestone 4 — Agent Orchestrator, Gemini Integration & Evidence Verification

- [ ] Implement abstract LLM provider interface and Gemini API adapter (`app/agent/`) with structured tool calling
- [ ] Implement lightweight finite state-machine orchestrator (`CREATED -> ... -> AWAITING_APPROVAL`)
- [ ] Implement Evidence Verification engine ensuring report findings map to recorded `EvidenceItem` IDs and separating `verified_evidence` from `ai_hypothesis`
- [ ] Implement structured bug report generator
- [ ] Expose REST endpoints (`POST /investigations`, `GET /investigations/{id}`) and SSE progress stream (`GET /investigations/{id}/events`)
- [ ] Add end-to-end mocked agent orchestration tests via Pytest

---

## Milestone 5 — Human Approval Gate & GitHub REST Integration

- [ ] Implement `app/integrations/` GitHub REST API client (`create_issue`)
- [ ] Implement `app/services/` approval service with `report_hash` verification, immutable `ApprovalRecord` persistence, and idempotent issue creation
- [ ] Expose approval endpoint (`POST /investigations/{id}/approval`)
- [ ] Add security & gating tests proving GitHub issue creation fails without explicit persisted approval and hash match

---

## Milestone 6 — React Frontend & Live SSE Experience

- [ ] Scaffold React + TypeScript + Vite + Tailwind CSS application in `frontend/`
- [ ] Build incident intake form (natural-language prompt, target URL, optional OpenAPI spec, target repo)
- [ ] Build live SSE investigation timeline view
- [ ] Build Evidence vs. Hypothesis comparison panel
- [ ] Build Human Approval review modal/page with editable issue title/body and explicit approve/reject controls
- [ ] Verify end-to-end integration against local FastAPI backend

---

## Milestone 7 — Deployment & Final Demo Readiness

- [ ] Configure backend deployment for Render (environment variables, Alembic migration step, health check)
- [ ] Configure frontend deployment for Vercel (`VITE_API_BASE_URL`, CORS alignment)
- [ ] Run full regression test suite (`pytest`) and live smoke test against a safe demo API
- [ ] Prepare hackathon demo script and final documentation polish
