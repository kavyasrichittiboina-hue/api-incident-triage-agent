# Frontend — API Incident Triage Agent

> **Status:** Milestone 1 placeholder documentation. Frontend application scaffolding is scheduled for a later milestone.

## Planned Stack

- **Framework:** React + TypeScript
- **Build Tool:** Vite
- **Styling:** Tailwind CSS
- **Backend Communication:** REST (JSON) and Server-Sent Events (SSE)
- **Deployment Target:** Vercel

## Planned Responsibilities

1. **Incident Submission:** Capture natural-language investigation requests, optional target base URLs, and optional OpenAPI specification URLs/uploads.
2. **Live Investigation Timeline (SSE):** Stream investigation plan steps, HTTP probe executions, verification outcomes, and state transitions in real time.
3. **Evidence vs. Hypothesis View:** Visually distinguish raw verified HTTP/OpenAPI evidence from AI-generated root-cause hypotheses.
4. **Human Approval Gate:** Present the structured bug report draft (title, severity, reproduction steps, expected vs. actual behavior, verified evidence) and require explicit user confirmation (approve/edit/reject) before triggering GitHub issue creation.
5. **Issue Confirmation:** Display the created GitHub issue link and audit status after backend confirmation.

## Security Rules

- Never store or bundle `GEMINI_API_KEY`, `GITHUB_TOKEN`, or target credentials in `frontend/`.
- Only `VITE_*` public configuration values (such as `VITE_API_BASE_URL`) may be exposed to the browser bundle.

## Directory Layout

- `src/` — Planned React components, hooks, SSE client, API client, and TypeScript types.
- `public/` — Static public assets.
