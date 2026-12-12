# Triage — API Incident Triage Agent (frontend)

React 18 + TypeScript + Vite + Tailwind CSS v4.

## Run

```bash
pnpm install

# Mock mode: no backend needed (uses .env.mock → VITE_USE_MOCK=true)
pnpm dev:mock

# Against a real backend
cp .env.example .env.local   # set VITE_API_BASE_URL, VITE_USE_MOCK=false
pnpm dev
```

Open http://localhost:5173. `pnpm typecheck` runs TypeScript; `pnpm build` produces `dist/`.

## Environment

| Variable | Meaning |
| --- | --- |
| `VITE_API_BASE_URL` | Backend origin. Requests go to `${VITE_API_BASE_URL}/api/...` |
| `VITE_USE_MOCK` | `true` serves in-browser sample data and a simulated SSE stream |

## Mock mode

Seeds four investigations into this browser:

1. **ISSUE_CREATED**: undocumented 500 on `GET /api/users`, a `SCHEMA_DIFF` finding and an issue URL.
2. **AWAITING_APPROVAL**: report with two verified findings and two hypotheses. Use "Simulate report revision (mock)" in the approval panel and then approve to see the 409 "report changed" flow.
3. **FAILED**: shows `failure_reason`.
4. **Running**: a mock SSE stream advances one status every 2 s. Creating a new investigation also starts a simulated run.

Mock state lives in `localStorage`; clear site data to reseed.

## Layout

```
src/api/        typed fetch client, fetch-based SSE reader (Bearer header), mock backend
src/types/      API contract types
src/hooks/      useInvestigation: SSE + debounced refetch + 3 s polling fallback
src/lib/        token storage, formatters, validation, status helpers
src/pages/      dashboard and investigation detail
src/components/ UI sections (pipeline, plan, steps, timeline, evidence, report, approval)
```

## Security notes

- Access tokens are kept only in `localStorage["investigations"]` and sent as `Authorization: Bearer`. They never appear in URLs, logs or error messages.
- Evidence, report and issue fields render as plain text. Only the issue body renders as markdown, with raw HTML skipped, `rehype-sanitize`, and links forced to `target="_blank" rel="noopener noreferrer"`.
- Approval sends the `report_version` and `report_hash` of the report on screen; a 409 shows "The report changed. Review the new version." and refetches.
