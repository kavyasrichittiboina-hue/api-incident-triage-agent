import type { InvestigationStatus, Severity } from '@/types'

export const PIPELINE: InvestigationStatus[] = [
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
]

export const RUNNING_STATUSES: InvestigationStatus[] = [
  'PLANNING',
  'INSPECTING_SPEC',
  'PROBING_API',
  'ANALYZING',
  'VERIFYING',
  'GENERATING_REPORT',
  'APPROVED',
  'DISPATCHING_ISSUE',
]

export const TERMINAL_STATUSES: InvestigationStatus[] = ['ISSUE_CREATED', 'REJECTED', 'FAILED']

export function isRunning(status: InvestigationStatus | undefined) {
  return !!status && RUNNING_STATUSES.includes(status)
}

export function isTerminal(status: InvestigationStatus | undefined) {
  return !!status && TERMINAL_STATUSES.includes(status)
}

export const STATUS_LABEL: Record<InvestigationStatus, string> = {
  CREATED: 'Created',
  PLANNING: 'Planning',
  INSPECTING_SPEC: 'Inspecting spec',
  PROBING_API: 'Probing API',
  ANALYZING: 'Analyzing',
  VERIFYING: 'Verifying',
  GENERATING_REPORT: 'Writing report',
  AWAITING_APPROVAL: 'Awaiting approval',
  APPROVED: 'Approved',
  DISPATCHING_ISSUE: 'Creating issue',
  ISSUE_CREATED: 'Issue created',
  REJECTED: 'Rejected',
  FAILED: 'Failed',
}

export const STAGE_SHORT_LABEL: Record<InvestigationStatus, string> = {
  CREATED: 'Created',
  PLANNING: 'Plan',
  INSPECTING_SPEC: 'Spec',
  PROBING_API: 'Probe',
  ANALYZING: 'Analyze',
  VERIFYING: 'Verify',
  GENERATING_REPORT: 'Report',
  AWAITING_APPROVAL: 'Approval',
  APPROVED: 'Approved',
  DISPATCHING_ISSUE: 'Dispatch',
  ISSUE_CREATED: 'Issue',
  REJECTED: 'Rejected',
  FAILED: 'Failed',
}

export type Tone = 'neutral' | 'running' | 'attention' | 'success' | 'danger' | 'warning' | 'muted'

export function statusTone(status: InvestigationStatus): Tone {
  if (status === 'AWAITING_APPROVAL') return 'attention'
  if (status === 'ISSUE_CREATED') return 'success'
  if (status === 'FAILED') return 'danger'
  if (status === 'REJECTED') return 'muted'
  if (isRunning(status)) return 'running'
  return 'neutral'
}

export const SEVERITY_ORDER: Severity[] = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']

export function isInvestigationStatus(value: unknown): value is InvestigationStatus {
  return typeof value === 'string' && (STATUS_LABEL as Record<string, string>)[value] !== undefined
}
