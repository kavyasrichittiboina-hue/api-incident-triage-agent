import type {
  Evidence,
  ExecutionStep,
  Investigation,
  IssueDraft,
  Plan,
  Report,
} from '@/types'

export function uid(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

export function fakeToken(): string {
  const bytes = new Uint8Array(24)
  crypto.getRandomValues(bytes)
  return `mock_${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')}`
}

export async function sha256Hex(text: string): Promise<string> {
  const data = new TextEncoder().encode(text)
  const digest = await crypto.subtle.digest('SHA-256', data)
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

export function iso(offsetMs: number, from = Date.now()): string {
  return new Date(from + offsetMs).toISOString()
}

function origin(url: string): string {
  try {
    return new URL(url).origin
  } catch {
    return url.replace(/\/+$/, '')
  }
}

export function buildPlan(hasSpec: boolean, fallback = false): Plan {
  const steps = [
    ...(hasSpec
      ? [{ tool: 'openapi_check', method: 'GET', path: '/api/users', purpose: 'Load the documented contract for the failing endpoint' }]
      : []),
    { tool: 'probe', method: 'GET', path: '/health', purpose: 'Baseline: confirm the service is reachable' },
    { tool: 'probe', method: 'GET', path: '/api/users', purpose: 'Reproduce the reported failure' },
    ...(hasSpec
      ? [{ tool: 'schema_diff', method: 'GET', path: '/api/users', purpose: 'Compare the live response against the contract' }]
      : []),
  ]
  return { used_fallback: fallback, steps }
}

export function buildHealthProbe(baseUrl: string, at: string): Evidence {
  return {
    id: uid(),
    evidence_type: 'HTTP_PROBE',
    source_tool: 'http_probe',
    created_at: at,
    evidence_data: {
      outcome: 'response',
      method: 'GET',
      url: `${origin(baseUrl)}/health`,
      status_code: 200,
      duration_ms: 84,
      headers: {
        'content-type': 'application/json',
        'x-request-id': 'req_7f3a91c2',
        'set-cookie': '[REDACTED]',
        server: 'nginx',
      },
      body_text: '{"status":"ok","uptime_s":482211}',
      body_truncated: false,
      error: null,
    },
  }
}

export function buildUsers500Probe(baseUrl: string, at: string): Evidence {
  const stack = [
    '{',
    '  "error": "Internal Server Error",',
    '  "message": "null value in column \\"email\\" violates not-null constraint",',
    '  "trace_id": "4bf92f3577b34da6",',
    '  "stack": [',
    '    "at UserRepository.list (src/repositories/user.ts:88:15)",',
    '    "at UsersController.index (src/controllers/users.ts:41:22)",',
    '    "at Layer.handle (node_modules/express/lib/router/layer.js:95:5)",',
    '    "at next (node_modules/express/lib/router/route.js:149:13)",',
    '    "at authenticate (src/middleware/auth.ts:27:9)",',
    '    "at processTicksAndRejections (node:internal/process/task_queues:95:5)"',
    '  ],',
    '  "context": {',
    '    "query": "SELECT id, email, display_name, created_at FROM users ORDER BY created_at DESC LIMIT $1",',
    '    "params": [50]',
  ].join('\n')
  return {
    id: uid(),
    evidence_type: 'HTTP_PROBE',
    source_tool: 'http_probe',
    created_at: at,
    evidence_data: {
      outcome: 'response',
      method: 'GET',
      url: `${origin(baseUrl)}/api/users`,
      status_code: 500,
      duration_ms: 1243,
      headers: {
        'content-type': 'application/json; charset=utf-8',
        'x-request-id': 'req_c81d0e44',
        authorization: '[REDACTED]',
        'x-powered-by': 'Express',
        'content-length': '2914',
      },
      body_text: stack,
      body_truncated: true,
      error: null,
    },
  }
}

export function buildContract(specUrl: string, at: string): Evidence {
  return {
    id: uid(),
    evidence_type: 'OPENAPI_CONTRACT',
    source_tool: 'openapi_inspector',
    created_at: at,
    evidence_data: {
      outcome: 'ok',
      spec_url: specUrl,
      spec_title: 'Accounts API',
      spec_version: '2.4.1',
      contract: {
        method: 'GET',
        path_template: '/api/users',
        summary: 'List users',
        parameters: [{ name: 'limit', in: 'query', schema: { type: 'integer', maximum: 100 } }],
        request_body_schema: null,
        responses: {
          '200': {
            description: 'A page of users',
            schema: {
              type: 'object',
              required: ['data', 'next_cursor'],
              properties: {
                data: {
                  type: 'array',
                  items: {
                    type: 'object',
                    required: ['id', 'email'],
                    properties: {
                      id: { type: 'string', format: 'uuid' },
                      email: { type: 'string', format: 'email' },
                      display_name: { type: 'string' },
                    },
                  },
                },
                next_cursor: { type: ['string', 'null'] },
              },
            },
          },
          '401': { description: 'Missing or invalid credentials' },
          '429': { description: 'Rate limited' },
        },
      },
      available_paths: null,
      error: null,
    },
  }
}

export function buildSchemaDiff(baseUrl: string, at: string): Evidence {
  return {
    id: uid(),
    evidence_type: 'SCHEMA_DIFF',
    source_tool: 'schema_diff',
    created_at: at,
    evidence_data: {
      method: 'GET',
      endpoint_url: `${origin(baseUrl)}/api/users`,
      status_code: 500,
      matched_response: null,
      documented_statuses: ['200', '401', '429'],
      schema_checked: false,
      conforms: false,
      findings: [
        {
          kind: 'undocumented_status',
          detail: 'Status 500 is not documented for GET /api/users (documented: 200, 401, 429).',
          path: '$',
        },
        {
          kind: 'schema_mismatch',
          detail: 'Response body does not match any documented response schema; it exposes a stack trace.',
          path: '$.stack',
        },
      ],
    },
  }
}

export function buildReport(
  probe500: Evidence,
  diff: Evidence | null,
  contract: Evidence | null,
  hash: string,
  version = 1,
): Report {
  const verified = [
    {
      statement: 'GET /api/users returned HTTP 500 on every attempt with a valid bearer token.',
      evidence_ids: [probe500.id],
    },
    ...(diff
      ? [
          {
            statement: 'HTTP 500 is not a documented response for GET /api/users in the OpenAPI contract.',
            evidence_ids: [diff.id, ...(contract ? [contract.id] : [])],
          },
        ]
      : []),
  ]
  return {
    version,
    report_hash: hash,
    title: 'GET /api/users returns undocumented 500 with stack trace',
    summary:
      'The list-users endpoint fails with an HTTP 500 for authenticated requests while the health check is green. The error body leaks a database constraint message and a server stack trace.',
    severity: 'HIGH',
    reproduction_steps: [
      'Obtain a valid bearer token for any user.',
      'Send GET /api/users?limit=50 with the Authorization header.',
      'Observe HTTP 500 with a JSON body that contains a stack trace.',
    ],
    expected_behavior: 'HTTP 200 with a page of users matching the documented schema.',
    actual_behavior: 'HTTP 500 with an internal error message and stack trace in the response body.',
    verified_findings: verified,
    hypotheses: [
      {
        statement: 'A recent migration allowed NULL emails, and the list serializer assumes email is always set.',
        confidence: 'MEDIUM',
      },
      {
        statement: 'Production error handling runs in development mode, which is why the stack trace is returned.',
        confidence: 'LOW',
      },
    ],
    next_steps: [
      'Query the users table for rows with a NULL email.',
      'Add a 500 handler that hides internal details in production.',
      'Add a contract test for GET /api/users against the OpenAPI spec.',
    ],
  }
}

export function reportHashInput(report: Omit<Report, 'report_hash'>): string {
  return JSON.stringify({ ...report })
}

export function buildIssueDraft(report: Report, repo: string, evidence: Evidence[]): IssueDraft {
  const lines = [
    `## Summary`,
    report.summary ?? '',
    '',
    `**Severity:** ${report.severity ?? 'Unknown'}`,
    '',
    `## Steps to reproduce`,
    ...(report.reproduction_steps ?? []).map((s, i) => `${i + 1}. ${s}`),
    '',
    `## Expected behavior`,
    report.expected_behavior ?? '',
    '',
    `## Actual behavior`,
    report.actual_behavior ?? '',
    '',
    `## Verified findings (tool-observed)`,
    ...(report.verified_findings ?? []).map((f) => `- ${f.statement}`),
    '',
    `## Hypotheses (AI, unverified)`,
    ...(report.hypotheses ?? []).map((h) => `- _${h.confidence ?? 'LOW'}_ — ${h.statement}`),
    '',
    `## Evidence`,
    '```',
    ...evidence
      .filter((e) => e.evidence_type === 'HTTP_PROBE')
      .map((e) => {
        const d = e.evidence_type === 'HTTP_PROBE' ? e.evidence_data : undefined
        return `${d?.method ?? ''} ${d?.url ?? ''} -> ${d?.status_code ?? d?.outcome ?? ''} (${d?.duration_ms ?? '?'} ms)`
      }),
    '```',
    '',
    `## Next steps`,
    ...(report.next_steps ?? []).map((s) => `- [ ] ${s}`),
    '',
    '<script>alert("raw html is never rendered")</script>',
    '',
    `_Filed by the API Incident Triage Agent after human approval. See the [OpenAPI docs](https://swagger.io/specification/)._`,
  ]
  return { title: `[Bug] ${report.title ?? 'API incident'}`, body_markdown: lines.join('\n'), repo }
}

export function step(
  order: number,
  name: string,
  status: ExecutionStep['status'],
  message: string,
  startedAt: string | null,
  completedAt: string | null,
): ExecutionStep {
  return {
    id: uid(),
    step_order: order,
    step_name: name,
    status,
    progress_message: message,
    started_at: startedAt,
    completed_at: completedAt,
  }
}

export function blankInvestigation(
  fields: Pick<Investigation, 'id' | 'prompt' | 'target_base_url'> &
    Partial<Investigation>,
): Investigation {
  return {
    title: null,
    openapi_url: null,
    github_repo: null,
    status: 'CREATED',
    failure_reason: null,
    severity: null,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    plan: null,
    steps: [],
    evidence: [],
    report: null,
    issue_draft: null,
    dispatch: null,
    ...fields,
  }
}
