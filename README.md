# API Incident Triage Agent
Live Demo Link:
https://api-incident-triage-frontend-6ozmvkklq-kavyasrichittiboina-5243.vercel.app/

**Edvinci AI Hackathon 2026 — PS-04 (Open Innovation)**  
*An AI-powered task-completion agent that investigates API incidents, verifies findings against real HTTP evidence, and creates GitHub issues only after explicit human approval.*

> **Project Status:** Milestone 1 (Architecture & Repository Foundation). No application runtime code, database schemas, LLM integrations, or UI components are implemented yet.

---

## Project Objective

API Incident Triage Agent is built to finish a real engineering workflow end-to-end—not act as a passive chatbot. Given a natural-language API incident or investigation request, the planned system will:

1. Accept API investigation requests in natural language.
2. Generate a structured investigation plan.
3. Inspect OpenAPI specifications (when provided) to understand expected contracts.
4. Execute bounded, SSRF-protected HTTP probes against authorized target endpoints via HTTPX.
5. Compare actual HTTP responses against expected schema/behavior.
6. Analyze failures using an LLM (Gemini API initially) grounded strictly in collected evidence.
7. Verify findings against recorded evidence—separating **verified evidence** from **AI-generated hypotheses**.
8. Generate a structured bug report.
9. Request explicit human approval before taking external action.
10. Create a GitHub issue **only after** backend-enforced human approval.

---

## Core Design Principles

- **Task Completion Over Chat:** Guided state-machine workflow from investigation intake to verified GitHub issue creation.
- **Evidence vs. Hypothesis Separation:** The LLM must never fabricate HTTP responses, test results, or verification outcomes. All claims in reports trace back to stored, deterministic HTTPX and OpenAPI inspection artifacts.
- **Human-in-the-Loop Gate:** GitHub issue creation is strictly blocked in the backend until a human explicitly reviews and approves the generated report.
- **Security by Default:** Strict target URL validation, SSRF protections (blocking private/loopback/link-local ranges), bounded timeouts/retries/redirects/payload sizes, and zero secret exposure in frontend or logs.
- **Modular Monolith:** Clean separation of concerns inside a single deployable backend for hackathon speed without premature microservice complexity.

---

## Planned Technology Stack

| Layer | Planned Technology |
| --- | --- |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS (Target: Vercel) |
| **Backend** | Python 3.11+, FastAPI, Pydantic (Target: Render or equivalent) |
| **AI & Orchestration** | Gemini API (function/tool calling), lightweight state-machine orchestrator (extensible to LangGraph) |
| **Tools & Integrations** | HTTPX, OpenAPI specification parser, GitHub REST API |
| **Database** | PostgreSQL, SQLAlchemy 2.x, Alembic |
| **Communication** | REST + Server-Sent Events (SSE) for real-time investigation progress |
| **Testing** | Pytest, HTTPX test client |

---

## Repository Structure

```text
api-incident-triage-agent/
├── frontend/                  # React + TypeScript + Vite + Tailwind UI (planned)
│   ├── src/
│   ├── public/
│   └── README.md
├── backend/                   # FastAPI modular monolith (planned)
│   ├── app/
│   │   ├── api/               # REST & SSE route handlers
│   │   ├── core/              # Settings, logging, lifespan config
│   │   ├── schemas/           # Pydantic request/response & report contracts
│   │   ├── models/            # SQLAlchemy 2.x ORM models
│   │   ├── repositories/      # Data access layer
│   │   ├── agent/             # State machine, LLM adapter, verification logic
│   │   ├── tools/             # HTTPX probe runner & OpenAPI inspector
│   │   ├── services/          # Business workflows (investigation, approval, reporting)
│   │   ├── integrations/      # GitHub REST API client
│   │   └── security/          # URL validation, SSRF guard, secret redaction
│   ├── tests/                 # Pytest + HTTPX test suites
│   └── README.md
├── docs/
│   ├── architecture.md            # System architecture, flows, Mermaid diagram, security
│   ├── architecture-decisions.md  # ADRs for stack and design choices
│   └── implementation-plan.md     # Milestone roadmap and implementation checklist
├── .env.example               # Placeholder environment variable names
├── .gitignore
└── README.md
```

---

## Documentation

- [System Architecture](docs/architecture.md) — Modular monolith layout, component responsibilities, data flow, agent lifecycle, tool boundaries, human approval gate, security boundaries, and Mermaid architecture diagram.
- [Architecture Decisions](docs/architecture-decisions.md) — Rationale for modular monolith, Gemini + lightweight state machine, HTTPX, PostgreSQL + SQLAlchemy 2.x, SSE, and approval enforcement.
- [Implementation Plan & Checklist](docs/implementation-plan.md) — Phased milestone checklist from foundation through deployment.
- [Backend Overview](backend/README.md) — Planned backend module layout and testing strategy.
- [Frontend Overview](frontend/README.md) — Planned frontend structure and Vercel deployment notes.

---

## Environment Configuration

Copy `.env.example` to `.env` (for local development in later milestones) and supply your own values. Never commit `.env` files or API keys to version control.
