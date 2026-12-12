export const INVESTIGATION_STATUSES = [
  'CREATED',
  'PLANNING',
  'INSPECTING_SPEC',
  'PROBING_API',
  'ANALYZING',
  'VERIFYING',
  'GENERATING_REPORT',
  'AWAITING_APPROVAL',
  'APPROVED',
  'DISPATCHING_ISSUE',
  'ISSUE_CREATED',
  'REJECTED',
  'FAILED',
] as const
export type InvestigationStatus = (typeof INVESTIGATION_STATUSES)[number]

export type StepStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'SKIPPED'
export type DispatchStatus = 'PENDING' | 'IN_PROGRESS' | 'SUCCEEDED' | 'FAILED'
export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type Confidence = 'LOW' | 'MEDIUM' | 'HIGH'
export type EvidenceType = 'HTTP_PROBE' | 'OPENAPI_CONTRACT' | 'SCHEMA_DIFF'

export interface PlanStep {
  tool?: string
  method?: string
  path?: string
  purpose?: string
}

export interface Plan {
  used_fallback?: boolean
  steps?: PlanStep[]
}

export interface ExecutionStep {
  id: string
  step_order?: number
  step_name?: string
  status?: StepStatus
  progress_message?: string | null
  started_at?: string | null
  completed_at?: string | null
}

export type ProbeOutcome = 'response' | 'timeout' | 'blocked' | 'error'

export interface HttpProbeData {
  outcome?: ProbeOutcome | string
  method?: string
  url?: string
  status_code?: number | null
  duration_ms?: number | null
  headers?: Record<string, string> | null
  body_text?: string | null
  body_truncated?: boolean
  error?: string | null
}

export type ContractOutcome = 'ok' | 'spec_unavailable' | 'spec_invalid' | 'endpoint_not_found'

export interface ContractResponse {
  description?: string
  schema?: unknown
}

export interface OpenApiContract {
  method?: string
  path_template?: string
  summary?: string
  parameters?: unknown
  request_body_schema?: unknown
  responses?: Record<string, ContractResponse>
}

export interface OpenApiContractData {
  outcome?: ContractOutcome | string
  spec_url?: string
  spec_title?: string
  spec_version?: string
  contract?: OpenApiContract | null
  available_paths?: string[] | null
  error?: string | null
}

export type FindingKind =
  | 'undocumented_status'
  | 'missing_required_field'
  | 'type_mismatch'
  | 'body_not_json'
  | 'schema_mismatch'

export interface SchemaFinding {
  kind?: FindingKind | string
  detail?: string
  path?: string
}

export interface SchemaDiffData {
  method?: string
  endpoint_url?: string
  status_code?: number | null
  matched_response?: string | null
  documented_statuses?: string[] | null
  schema_checked?: boolean
  conforms?: boolean
  findings?: SchemaFinding[] | null
}

interface EvidenceBase {
  id: string
  source_tool?: string
  created_at?: string
}

export type Evidence =
  | (EvidenceBase & { evidence_type: 'HTTP_PROBE'; evidence_data?: HttpProbeData })
  | (EvidenceBase & { evidence_type: 'OPENAPI_CONTRACT'; evidence_data?: OpenApiContractData })
  | (EvidenceBase & { evidence_type: 'SCHEMA_DIFF'; evidence_data?: SchemaDiffData })

export interface VerifiedFinding {
  statement?: string
  evidence_ids?: string[]
}

export interface Hypothesis {
  statement?: string
  confidence?: Confidence
}

export interface Report {
  version: number
  report_hash: string
  title?: string
  summary?: string
  severity?: Severity
  reproduction_steps?: string[]
  expected_behavior?: string
  actual_behavior?: string
  verified_findings?: VerifiedFinding[]
  hypotheses?: Hypothesis[]
  next_steps?: string[]
}

export interface IssueDraft {
  title?: string
  body_markdown?: string
  repo?: string | null
}

export interface Dispatch {
  status?: DispatchStatus
  error?: string | null
  issue_url?: string | null
}

export interface Investigation {
  id: string
  title?: string | null
  prompt?: string
  target_base_url?: string
  openapi_url?: string | null
  github_repo?: string | null
  status: InvestigationStatus
  failure_reason?: string | null
  severity?: Severity | null
  created_at?: string
  updated_at?: string
  plan?: Plan | null
  steps?: ExecutionStep[] | null
  evidence?: Evidence[] | null
  report?: Report | null
  issue_draft?: IssueDraft | null
  dispatch?: Dispatch | null
}

export interface CreateInvestigationInput {
  prompt: string
  target_base_url: string
  openapi_url?: string
  github_repo?: string
}

export interface CreateInvestigationResponse {
  id: string
  status: 'CREATED'
  access_token: string
}

export type ApprovalDecision = 'APPROVED' | 'REJECTED'

export interface ApprovalInput {
  decision: ApprovalDecision
  report_version: number
  report_hash: string
  comment?: string
}

export interface ApprovalResponse {
  status: 'APPROVED' | 'REJECTED'
}

export type StreamEventType =
  | 'status_changed'
  | 'step_started'
  | 'step_finished'
  | 'tool_call'
  | 'evidence_added'
  | 'report_ready'
  | 'error'

export interface StreamEvent {
  type: StreamEventType
  message: string
  timestamp: string
  payload?: Record<string, unknown>
}

export interface StoredInvestigation {
  id: string
  title: string
  created_at: string
  access_token: string
}
