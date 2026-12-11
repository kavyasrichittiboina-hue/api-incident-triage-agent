# Backend — API Incident Triage Agent

> **Status:** Milestone 1 placeholder documentation. No Python runtime code, FastAPI routes, database models, or integrations are implemented yet.

## Planned Stack

- **Runtime:** Python 3.11+
- **Web Framework:** FastAPI + Pydantic v2
- **Database:** PostgreSQL + SQLAlchemy 2.x + Alembic
- **AI / LLM:** Gemini API with tool/function calling and a lightweight state-machine orchestrator (extensible to LangGraph)
- **HTTP & Spec Tooling:** HTTPX (async client), OpenAPI specification parser
- **External Integrations:** GitHub REST API
- **Testing:** Pytest + HTTPX test client
- **Deployment Target:** Render (or equivalent Python web service provider)

## Planned Modular Monolith Structure (`app/`)

| Package | Responsibility |
| --- | --- |
| `app/api/` | FastAPI REST endpoints and SSE event stream routes |
| `app/core/` | Application configuration, environment loading, structured logging (with secret redaction) |
| `app/schemas/` | Pydantic v2 DTOs for requests, investigation plans, evidence items, bug reports, and approval payloads |
| `app/models/` | SQLAlchemy 2.x ORM models (investigations, plans, probe evidence, reports, approval audit records) |
| `app/repositories/` | Persistence abstraction over SQLAlchemy sessions |
| `app/agent/` | Lightweight state-machine orchestrator, Gemini LLM adapter, prompt contracts, and evidence verification logic |
| `app/tools/` | Bounded HTTPX endpoint probe runner and OpenAPI specification inspector |
| `app/services/` | Domain orchestration services (investigation lifecycle, failure comparison, report generation, approval enforcement) |
| `app/integrations/` | GitHub REST API client (invoked exclusively after backend approval verification) |
| `app/security/` | URL validation, SSRF protection (DNS/IP resolution checks), redirect/payload guards, header redaction |

## Testing Strategy (`tests/`)

- Unit tests for SSRF/URL validation, OpenAPI diffing, state transitions, and evidence verification rules.
- Integration tests using Pytest and HTTPX test client (`AsyncClient`) with mocked HTTP targets, LLM adapters, and GitHub API responses.
- Verification tests ensuring GitHub issue creation is rejected unless an explicit persisted approval record exists.
