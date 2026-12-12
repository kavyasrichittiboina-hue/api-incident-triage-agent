import { ApiError } from '@/api/errors'
import { saveStoredInvestigation, listStoredInvestigations, removeStoredInvestigation } from '@/lib/token-storage'
import { isRunning } from '@/lib/status'
import { truncate } from '@/lib/format'
import { validateInvestigationInput } from '@/lib/validation'
import type {
  ApprovalInput,
  ApprovalResponse,
  CreateInvestigationInput,
  CreateInvestigationResponse,
  Evidence,
  Investigation,
  InvestigationStatus,
  StreamEvent,
} from '@/types'
import type { StreamHandlers, StreamSubscription } from '@/api/sse'
import {
  blankInvestigation,
  buildContract,
  buildHealthProbe,
  buildIssueDraft,
  buildPlan,
  buildReport,
  buildSchemaDiff,
  buildUsers500Probe,
  fakeToken,
  iso,
  step,
  uid,
} from './builders'

const DB_KEY = 'mock_db'
const TICK_MS = 2000

interface MockDb {
  investigations: Record<string, Investigation>
  tokens: Record<string, string>
  events: Record<string, StreamEvent[]>
}

let db: MockDb = loadDb()
const timers = new Map<string, ReturnType<typeof setInterval>>()
const listeners = new Map<string, Set<(e: StreamEvent) => void>>()

function loadDb(): MockDb {
  try {
    const raw = localStorage.getItem(DB_KEY)
    if (raw) return JSON.parse(raw) as MockDb
  } catch {
    // fall through to seeding
  }
  return seed()
}

function persist() {
  localStorage.setItem(DB_KEY, JSON.stringify(db))
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function wait(min = 200, max = 450) {
  return new Promise((r) => setTimeout(r, min + Math.random() * (max - min)))
}

/** Deterministic 64-char hex digest (mock stand-in for SHA-256). */
function hash64(text: string): string {
  let out = ''
  for (let round = 0; round < 8; round++) {
    let h = 0x811c9dc5 ^ (round * 0x9e3779b1)
    for (let i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i)
      h = Math.imul(h, 0x01000193)
    }
    out += (h >>> 0).toString(16).padStart(8, '0')
  }
  return out
}

function hasSpec(inv: Investigation) {
  return Boolean(inv.openapi_url)
}

function isUnreachable(inv: Investigation) {
  return /unreachable|internal\.example/i.test(inv.target_base_url ?? '')
}

function titleFromPrompt(prompt: string) {
  const t = truncate(prompt.replace(/^(investigate|check|find out)\s+(why\s+)?/i, ''), 56)
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : 'API investigation'
}

// ───────────────────────── seed data ─────────────────────────

function seed(): MockDb {
  const fresh: MockDb = { investigations: {}, tokens: {}, events: {} }
  const now = Date.now()

  const add = (inv: Investigation, events: StreamEvent[]) => {
    const token = fakeToken()
    fresh.investigations[inv.id] = inv
    fresh.tokens[inv.id] = token
    fresh.events[inv.id] = events
    saveStoredInvestigation({
      id: inv.id,
      title: inv.title ?? truncate(inv.prompt, 60),
      created_at: inv.created_at ?? new Date().toISOString(),
      access_token: token,
    })
  }

  const ev = (type: StreamEvent['type'], message: string, at: string, payload = {}): StreamEvent => ({
    type,
    message,
    timestamp: at,
    payload,
  });

  // 1. Completed: ISSUE_CREATED
  {
    const t0 = now - 2 * 86_400_000
    const base = 'https://api.acme-accounts.dev'
    const spec = `${base}/openapi.json`
    const contract = buildContract(spec, iso(6_000, t0))
    const health = buildHealthProbe(base, iso(9_000, t0))
    const users = buildUsers500Probe(base, iso(11_000, t0))
    const diff = buildSchemaDiff(base, iso(14_000, t0))
    const evidence: Evidence[] = [contract, health, users, diff]
    const report = buildReport(users, diff, contract, '')
    report.report_hash = hash64(JSON.stringify(report))
    const repo = 'acme/accounts-api'
    add(
      blankInvestigation({
        id: uid(),
        title: 'GET /api/users returns 500 for authenticated requests',
        prompt:
          'Investigate why GET /api/users returns HTTP 500 for logged-in users since this morning. Health check looks fine.',
        target_base_url: base,
        openapi_url: spec,
        github_repo: repo,
        status: 'ISSUE_CREATED',
        severity: 'HIGH',
        created_at: iso(0, t0),
        updated_at: iso(48_000, t0),
        plan: buildPlan(true),
        steps: [
          step(1, 'plan investigation', 'COMPLETED', 'Planned 4 tool calls.', iso(1_000, t0), iso(4_200, t0)),
          step(2, 'openapi_check GET /api/users', 'COMPLETED', 'Found GET /api/users in Accounts API 2.4.1; documents 200, 401, 429.', iso(4_300, t0), iso(6_000, t0)),
          step(3, 'probe GET /health', 'COMPLETED', 'GET /health returned HTTP 200 in 84 ms.', iso(6_100, t0), iso(9_000, t0)),
          step(4, 'probe GET /api/users', 'COMPLETED', 'GET /api/users returned HTTP 500.', iso(9_100, t0), iso(11_000, t0)),
          step(5, 'schema_diff GET /api/users', 'COMPLETED', '2 contract findings: undocumented 500, schema mismatch.', iso(11_100, t0), iso(14_000, t0)),
          step(6, 'verify findings', 'COMPLETED', '2 findings verified against evidence.', iso(14_100, t0), iso(17_500, t0)),
          step(7, 'generate bug report', 'COMPLETED', 'Report v1 ready for review.', iso(17_600, t0), iso(24_000, t0)),
          step(8, 'dispatch GitHub issue', 'COMPLETED', `Created issue #142 in ${repo}.`, iso(40_000, t0), iso(48_000, t0)),
        ],
        evidence,
        report,
        issue_draft: buildIssueDraft(report, repo, evidence),
        dispatch: { status: 'SUCCEEDED', error: null, issue_url: `https://github.com/${repo}/issues/142` },
      }),
      [
        ev('status_changed', 'Investigation started.', iso(500, t0)),
        ev('status_changed', 'Status changed to PLANNING.', iso(1_000, t0)),
        ev('tool_call', 'openapi_check GET /api/users', iso(4_400, t0)),
        ev('evidence_added', 'OpenAPI contract loaded.', iso(6_000, t0)),
        ev('tool_call', 'http_probe GET /api/users', iso(9_200, t0)),
        ev('evidence_added', 'GET /api/users returned HTTP 500.', iso(11_000, t0)),
        ev('evidence_added', 'Schema diff recorded 2 findings.', iso(14_000, t0)),
        ev('report_ready', 'Report v1 is ready for review.', iso(24_000, t0)),
        ev('status_changed', 'Status changed to AWAITING_APPROVAL.', iso(24_100, t0)),
        ev('status_changed', 'Approved by a human reviewer.', iso(38_000, t0)),
        ev('status_changed', `Issue created: https://github.com/${repo}/issues/142`, iso(48_000, t0)),
      ],
    )
  }

  // 2. Awaiting approval
  {
    const t0 = now - 25 * 60_000
    const base = 'https://payments.globex.io'
    const spec = `${base}/docs/openapi.yaml`
    const contract = buildContract(spec, iso(5_000, t0))
    const health = buildHealthProbe(base, iso(8_000, t0))
    const users = buildUsers500Probe(base, iso(10_500, t0))
    const diff = buildSchemaDiff(base, iso(13_000, t0))
    const evidence: Evidence[] = [contract, health, users, diff]
    const report = buildReport(users, diff, contract, '')
    report.report_hash = hash64(JSON.stringify(report))
    const repo = 'globex/payments-platform'
    add(
      blankInvestigation({
        id: uid(),
        title: 'User listing fails after the v2.4 deploy',
        prompt: 'After the v2.4 deploy, the admin dashboard cannot load users. Find out what the API is returning.',
        target_base_url: base,
        openapi_url: spec,
        github_repo: repo,
        status: 'AWAITING_APPROVAL',
        severity: 'HIGH',
        created_at: iso(0, t0),
        updated_at: iso(22_000, t0),
        plan: buildPlan(true),
        steps: [
          step(1, 'plan investigation', 'COMPLETED', 'Planned 4 tool calls.', iso(800, t0), iso(3_500, t0)),
          step(2, 'openapi_check GET /api/users', 'COMPLETED', 'Found GET /api/users in Accounts API 2.4.1; documents 200, 401, 429.', iso(3_600, t0), iso(5_000, t0)),
          step(3, 'probe GET /health', 'COMPLETED', 'GET /health returned HTTP 200 in 84 ms.', iso(5_100, t0), iso(8_000, t0)),
          step(4, 'probe GET /api/users', 'COMPLETED', 'GET /api/users returned HTTP 500.', iso(8_100, t0), iso(10_500, t0)),
          step(5, 'schema_diff GET /api/users', 'COMPLETED', '2 contract findings: undocumented 500, schema mismatch.', iso(10_600, t0), iso(13_000, t0)),
          step(6, 'verify findings', 'COMPLETED', '2 findings verified, 2 hypotheses kept as unverified.', iso(13_100, t0), iso(16_000, t0)),
          step(7, 'generate bug report', 'COMPLETED', 'Report v1 ready for review.', iso(16_100, t0), iso(22_000, t0)),
        ],
        evidence,
        report,
        issue_draft: buildIssueDraft(report, repo, evidence),
        dispatch: null,
      }),
      [
        ev('status_changed', 'Investigation started.', iso(300, t0)),
        ev('tool_call', 'openapi_check GET /api/users', iso(3_700, t0)),
        ev('evidence_added', 'OpenAPI contract loaded.', iso(5_000, t0)),
        ev('tool_call', 'http_probe GET /health', iso(5_200, t0)),
        ev('tool_call', 'http_probe GET /api/users', iso(8_200, t0)),
        ev('evidence_added', 'GET /api/users returned HTTP 500.', iso(10_500, t0)),
        ev('evidence_added', 'Schema diff recorded 2 findings.', iso(13_000, t0)),
        ev('report_ready', 'Report v1 is ready for review.', iso(22_000, t0)),
        ev('status_changed', 'Status changed to AWAITING_APPROVAL. Waiting for a human.', iso(22_100, t0)),
      ],
    )
  }

  // 3. Failed
  {
    const t0 = now - 3 * 3_600_000
    const base = 'https://staging.internal.example'
    const timeout: Evidence = {
      id: uid(),
      evidence_type: 'HTTP_PROBE',
      source_tool: 'http_probe',
      created_at: iso(14_000, t0),
      evidence_data: {
        outcome: 'timeout',
        method: 'GET',
        url: `${base}/health`,
        status_code: null,
        duration_ms: 10_000,
        headers: null,
        body_text: null,
        body_truncated: false,
        error: 'No response within 10 000 ms.',
      },
    }
    const blocked: Evidence = {
      id: uid(),
      evidence_type: 'HTTP_PROBE',
      source_tool: 'http_probe',
      created_at: iso(15_000, t0),
      evidence_data: {
        outcome: 'blocked',
        method: 'POST',
        url: `${base}/api/orders`,
        status_code: null,
        duration_ms: 2,
        headers: null,
        body_text: null,
        body_truncated: false,
        error: 'Blocked by safety policy: target resolves to a private network address.',
      },
    }
    add(
      blankInvestigation({
        id: uid(),
        title: 'Checkout endpoint times out on staging',
        prompt: 'Checkout on staging hangs forever when submitting an order. Investigate the orders API.',
        target_base_url: base,
        openapi_url: null,
        github_repo: null,
        status: 'FAILED',
        failure_reason:
          'All probes to staging.internal.example timed out or were blocked. The target is not reachable from the agent, so no report could be produced.',
        created_at: iso(0, t0),
        updated_at: iso(16_000, t0),
        plan: { ...buildPlan(false, true), steps: [
          { tool: 'probe', method: 'GET', path: '/health', purpose: 'Baseline: confirm the service is reachable' },
          { tool: 'probe', method: 'POST', path: '/api/orders', purpose: 'Reproduce the reported hang' },
        ] },
        steps: [
          step(1, 'plan investigation', 'COMPLETED', 'AI planner unavailable; using the safe default plan.', iso(500, t0), iso(3_000, t0)),
          step(2, 'inspect OpenAPI spec', 'SKIPPED', 'No spec URL was provided.', null, null),
          step(3, 'probe GET /health', 'FAILED', 'Timed out after 10 000 ms.', iso(3_100, t0), iso(14_000, t0)),
          step(4, 'probe POST /api/orders', 'FAILED', 'Blocked by safety policy.', iso(14_100, t0), iso(15_000, t0)),
        ],
        evidence: [timeout, blocked],
      }),
      [
        ev('status_changed', 'Investigation started.', iso(200, t0)),
        ev('error', 'AI planning unavailable; falling back to the default plan.', iso(2_900, t0)),
        ev('tool_call', 'http_probe GET /health', iso(3_200, t0)),
        ev('evidence_added', 'Probe timed out.', iso(14_000, t0)),
        ev('evidence_added', 'Probe blocked by safety policy.', iso(15_000, t0)),
        ev('status_changed', 'Status changed to FAILED.', iso(16_000, t0)),
      ],
    )
  }

  // 4. Running (advances every 2 s)
  {
    const t0 = now - 6_000
    const base = 'https://api.initech.app'
    add(
      blankInvestigation({
        id: uid(),
        title: 'Users endpoint returns 500 intermittently',
        prompt: 'Investigate why my users API returns HTTP 500 intermittently for valid tokens.',
        target_base_url: base,
        openapi_url: null,
        github_repo: 'initech/core-api',
        status: 'PLANNING',
        created_at: iso(0, t0),
        updated_at: iso(1_000, t0),
        steps: [step(1, 'plan investigation', 'RUNNING', 'Asking the planner for an investigation plan…', iso(1_000, t0), null)],
      }),
      [
        ev('status_changed', 'Investigation started.', iso(200, t0)),
        ev('status_changed', 'Status changed to PLANNING.', iso(1_000, t0)),
        ev('step_started', 'plan investigation', iso(1_000, t0)),
      ],
    )
  }

  // 5. Stale entry: stored locally, but the backend no longer has it (404).
  saveStoredInvestigation({
    id: uid(),
    title: 'Old investigation from a previous session',
    created_at: new Date(now - 9 * 86_400_000).toISOString(),
    access_token: fakeToken(),
  })

  localStorage.setItem(DB_KEY, JSON.stringify(fresh))
  return fresh
}

// ───────────────────────── simulation ─────────────────────────

function emit(id: string, type: StreamEvent['type'], message: string, payload: Record<string, unknown> = {}) {
  const event: StreamEvent = { type, message, timestamp: new Date().toISOString(), payload }
  const log = (db.events[id] ??= [])
  log.push(event)
  if (log.length > 200) log.splice(0, log.length - 200)
  listeners.get(id)?.forEach((fn) => fn(event))
}

function nextOrder(inv: Investigation) {
  return (inv.steps?.reduce((m, s) => Math.max(m, s.step_order ?? 0), 0) ?? 0) + 1
}

function startStep(inv: Investigation, name: string, message: string) {
  inv.steps = [...(inv.steps ?? []), step(nextOrder(inv), name, 'RUNNING', message, new Date().toISOString(), null)]
  emit(inv.id, 'step_started', name)
}

function finishRunningStep(inv: Investigation, status: 'COMPLETED' | 'FAILED', message: string) {
  const running = inv.steps?.find((s) => s.status === 'RUNNING')
  if (!running) return
  running.status = status
  running.progress_message = message
  running.completed_at = new Date().toISOString()
  emit(inv.id, 'step_finished', `${running.step_name}: ${message}`, { step_id: running.id })
}

function setStatus(inv: Investigation, status: InvestigationStatus, message?: string) {
  inv.status = status
  inv.updated_at = new Date().toISOString()
  emit(inv.id, 'status_changed', message ?? `Status changed to ${status}.`, { status })
}

function addEvidence(inv: Investigation, evidence: Evidence, message: string) {
  inv.evidence = [...(inv.evidence ?? []), evidence]
  emit(inv.id, 'evidence_added', message, { evidence_id: evidence.id })
}

function find<T extends Evidence['evidence_type']>(inv: Investigation, type: T, predicate?: (e: Evidence) => boolean) {
  return inv.evidence?.find((e) => e.evidence_type === type && (!predicate || predicate(e))) ?? null
}

function tick(id: string) {
  const inv = db.investigations[id]
  if (!inv) return stopSim(id)
  const now = new Date().toISOString()
  const repo = inv.github_repo ?? null

  switch (inv.status) {
    case 'CREATED': {
      inv.title = titleFromPrompt(inv.prompt ?? '')
      setStatus(inv, 'PLANNING')
      startStep(inv, 'plan investigation', 'Asking the planner for an investigation plan…')
      break
    }
    case 'PLANNING': {
      inv.plan = buildPlan(hasSpec(inv))
      if (!inv.title) inv.title = titleFromPrompt(inv.prompt ?? '')
      finishRunningStep(inv, 'COMPLETED', `Planned ${inv.plan.steps?.length ?? 0} tool calls.`)
      if (hasSpec(inv)) {
        setStatus(inv, 'INSPECTING_SPEC')
        startStep(inv, 'openapi_check GET /api/users', 'Fetching and parsing the OpenAPI spec…')
        emit(id, 'tool_call', `openapi_check ${inv.openapi_url}`)
      } else {
        inv.steps = [
          ...(inv.steps ?? []),
          step(nextOrder(inv), 'inspect OpenAPI spec', 'SKIPPED', 'No spec URL was provided.', null, null),
        ]
        setStatus(inv, 'PROBING_API', 'No OpenAPI spec given; skipping contract inspection.')
        startStep(inv, 'probe GET /health', 'Sending baseline request…')
        emit(id, 'tool_call', `http_probe GET ${inv.target_base_url}/health`)
      }
      break
    }
    case 'INSPECTING_SPEC': {
      addEvidence(inv, buildContract(inv.openapi_url ?? '', now), 'OpenAPI contract loaded.')
      finishRunningStep(inv, 'COMPLETED', 'Found GET /api/users; documents 200, 401, 429.')
      setStatus(inv, 'PROBING_API')
      startStep(inv, 'probe GET /health', 'Sending baseline request…')
      emit(id, 'tool_call', `http_probe GET ${inv.target_base_url}/health`)
      break
    }
    case 'PROBING_API': {
      if (isUnreachable(inv)) {
        addEvidence(
          inv,
          {
            id: uid(),
            evidence_type: 'HTTP_PROBE',
            source_tool: 'http_probe',
            created_at: now,
            evidence_data: {
              outcome: 'timeout',
              method: 'GET',
              url: `${inv.target_base_url}/health`,
              status_code: null,
              duration_ms: 10_000,
              error: 'No response within 10 000 ms.',
            },
          },
          'Probe timed out.',
        )
        finishRunningStep(inv, 'FAILED', 'Timed out after 10 000 ms.')
        inv.failure_reason = 'The target API did not respond to any probe, so no report could be produced.'
        setStatus(inv, 'FAILED')
        stopSim(id)
        break
      }
      addEvidence(inv, buildHealthProbe(inv.target_base_url ?? '', now), 'GET /health returned HTTP 200.')
      finishRunningStep(inv, 'COMPLETED', 'GET /health returned HTTP 200 in 84 ms.')
      emit(id, 'tool_call', `http_probe GET ${inv.target_base_url}/api/users`)
      const users = buildUsers500Probe(inv.target_base_url ?? '', now)
      inv.steps = [
        ...(inv.steps ?? []),
        step(nextOrder(inv), 'probe GET /api/users', 'COMPLETED', 'GET /api/users returned HTTP 500.', now, new Date(Date.now() + 1243).toISOString()),
      ]
      addEvidence(inv, users, 'GET /api/users returned HTTP 500.')
      setStatus(inv, 'ANALYZING')
      startStep(
        inv,
        hasSpec(inv) ? 'schema_diff GET /api/users' : 'analyze probe results',
        hasSpec(inv) ? 'Comparing live response with the contract…' : 'Looking for patterns in the responses…',
      )
      break
    }
    case 'ANALYZING': {
      if (hasSpec(inv)) {
        addEvidence(inv, buildSchemaDiff(inv.target_base_url ?? '', now), 'Schema diff recorded 2 findings.')
        finishRunningStep(inv, 'COMPLETED', '2 contract findings: undocumented 500, schema mismatch.')
      } else {
        finishRunningStep(inv, 'COMPLETED', 'Baseline healthy; /api/users fails with 500 and leaks a stack trace.')
      }
      setStatus(inv, 'VERIFYING')
      startStep(inv, 'verify findings', 'Checking every claim against collected evidence…')
      break
    }
    case 'VERIFYING': {
      finishRunningStep(inv, 'COMPLETED', 'Findings verified; hypotheses kept as unverified.')
      setStatus(inv, 'GENERATING_REPORT')
      startStep(inv, 'generate bug report', 'Writing the report…')
      break
    }
    case 'GENERATING_REPORT': {
      const users = find(inv, 'HTTP_PROBE', (e) => e.evidence_type === 'HTTP_PROBE' && e.evidence_data?.status_code === 500)
      if (!users) {
        inv.failure_reason = 'No failing response was observed, so there is nothing to report.'
        finishRunningStep(inv, 'FAILED', 'No evidence of a failure.')
        setStatus(inv, 'FAILED')
        stopSim(id)
        break
      }
      const report = buildReport(users, find(inv, 'SCHEMA_DIFF'), find(inv, 'OPENAPI_CONTRACT'), '')
      report.report_hash = hash64(JSON.stringify(report) + inv.id)
      inv.report = report
      inv.severity = report.severity ?? null
      inv.issue_draft = repo ? buildIssueDraft(report, repo, inv.evidence ?? []) : null
      finishRunningStep(inv, 'COMPLETED', `Report v${report.version} ready for review.`)
      emit(id, 'report_ready', `Report v${report.version} is ready for review.`)
      setStatus(inv, 'AWAITING_APPROVAL', 'Status changed to AWAITING_APPROVAL. Waiting for a human.')
      stopSim(id)
      break
    }
    case 'APPROVED': {
      inv.dispatch = { status: 'IN_PROGRESS', error: null, issue_url: null }
      setStatus(inv, 'DISPATCHING_ISSUE')
      startStep(inv, 'dispatch GitHub issue', `Creating issue in ${repo}…`)
      emit(id, 'tool_call', `github.create_issue ${repo}`)
      break
    }
    case 'DISPATCHING_ISSUE': {
      if (repo && /fail/i.test(repo)) {
        const error = 'GitHub returned 403: Resource not accessible by integration.'
        inv.dispatch = { status: 'FAILED', error, issue_url: null }
        finishRunningStep(inv, 'FAILED', error)
        inv.failure_reason = 'The GitHub issue could not be created.'
        emit(id, 'error', error)
        setStatus(inv, 'FAILED')
      } else {
        const n = 100 + Math.floor(Math.random() * 400)
        const url = `https://github.com/${repo}/issues/${n}`
        inv.dispatch = { status: 'SUCCEEDED', error: null, issue_url: url }
        finishRunningStep(inv, 'COMPLETED', `Created issue #${n} in ${repo}.`)
        setStatus(inv, 'ISSUE_CREATED', `Issue created: ${url}`)
      }
      stopSim(id)
      break
    }
    default:
      stopSim(id)
  }
  persist()
}

function ensureSim(id: string) {
  const inv = db.investigations[id]
  if (!inv || timers.has(id)) return
  if (inv.status === 'CREATED' || isRunning(inv.status)) {
    timers.set(id, setInterval(() => tick(id), TICK_MS))
  }
}

function stopSim(id: string) {
  const t = timers.get(id)
  if (t) clearInterval(t)
  timers.delete(id)
}

// ───────────────────────── mock API ─────────────────────────

function authorize(id: string, token: string | null): Investigation {
  const inv = db.investigations[id]
  if (!inv) throw new ApiError(404, 'Investigation not found')
  if (!token || db.tokens[id] !== token) throw new ApiError(401, 'Invalid token')
  return inv
}

export async function mockCreateInvestigation(input: CreateInvestigationInput): Promise<CreateInvestigationResponse> {
  await wait(500, 900)
  const errors = validateInvestigationInput(input)
  const first = Object.values(errors)[0]
  if (first) throw new ApiError(422, first)
  const id = uid()
  const token = fakeToken()
  db.investigations[id] = blankInvestigation({
    id,
    prompt: input.prompt.trim(),
    target_base_url: input.target_base_url.trim(),
    openapi_url: input.openapi_url?.trim() || null,
    github_repo: input.github_repo?.trim() || null,
  })
  db.tokens[id] = token
  db.events[id] = []
  emit(id, 'status_changed', 'Investigation created.', { status: 'CREATED' })
  persist()
  ensureSim(id)
  return { id, status: 'CREATED', access_token: token }
}

export async function mockGetInvestigation(id: string, token: string | null): Promise<Investigation> {
  await wait()
  const inv = authorize(id, token)
  ensureSim(id)
  return clone(inv)
}

export async function mockSubmitApproval(
  id: string,
  token: string | null,
  input: ApprovalInput,
): Promise<ApprovalResponse> {
  await wait(500, 800)
  const inv = authorize(id, token)
  if (inv.status !== 'AWAITING_APPROVAL') throw new ApiError(409, 'Investigation is not awaiting approval.')
  if (!inv.report || inv.report.version !== input.report_version || inv.report.report_hash !== input.report_hash) {
    throw new ApiError(409, 'The report changed since it was displayed.')
  }
  if (input.decision === 'APPROVED') {
    if (!inv.github_repo) throw new ApiError(409, 'No repository is configured.')
    inv.dispatch = { status: 'PENDING', error: null, issue_url: null }
    setStatus(inv, 'APPROVED', 'Approved by a human reviewer.')
    persist()
    ensureSim(id)
    return { status: 'APPROVED' }
  }
  setStatus(inv, 'REJECTED', input.comment ? `Rejected: ${input.comment.slice(0, 200)}` : 'Rejected by a human reviewer.')
  persist()
  return { status: 'REJECTED' }
}

export function mockSubscribe(id: string, token: string, handlers: StreamHandlers): StreamSubscription {
  let closed = false
  const listener = (e: StreamEvent) => {
    if (!closed) handlers.onEvent(e)
  }
  setTimeout(() => {
    if (closed) return
    try {
      authorize(id, token)
    } catch (e) {
      handlers.onFatal(e instanceof ApiError ? e.status : 404)
      return
    }
    handlers.onConnected()
    for (const e of db.events[id] ?? []) handlers.onEvent(e)
    const set = listeners.get(id) ?? new Set()
    set.add(listener)
    listeners.set(id, set)
    ensureSim(id)
  }, 150)
  return {
    close() {
      closed = true
      listeners.get(id)?.delete(listener)
    },
  }
}

/** Mock-only: rewrite the report so the next approval attempt returns 409. */
export function mockReviseReport(id: string) {
  const inv = db.investigations[id]
  if (!inv?.report || inv.status !== 'AWAITING_APPROVAL') return
  const nextVersion = inv.report.version + 1
  inv.report = {
    ...inv.report,
    version: nextVersion,
    summary: `${inv.report.summary ?? ''} A follow-up probe confirmed the failure is consistent across retries.`,
  }
  inv.report.report_hash = hash64(JSON.stringify(inv.report) + nextVersion)
  if (inv.issue_draft && inv.github_repo) inv.issue_draft = buildIssueDraft(inv.report, inv.github_repo, inv.evidence ?? [])
  // Deliberately silent (no event) so the UI keeps showing the stale version and approval hits 409.
  persist()
}

export function resetMockData() {
  timers.forEach((t) => clearInterval(t))
  timers.clear()
  for (const item of listStoredInvestigations()) removeStoredInvestigation(item.id)
  localStorage.removeItem(DB_KEY)
  db = seed()
}
