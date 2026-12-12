import { Check, Eye, Loader2, Minus, X, Ban, CircleCheckBig } from 'lucide-react'
import { cn } from '@/lib/utils'
import { PIPELINE, STAGE_SHORT_LABEL, STATUS_LABEL, isRunning } from '@/lib/status'
import type { Investigation, InvestigationStatus } from '@/types'

type StageState = 'done' | 'current' | 'skipped' | 'upcoming' | 'halted'

interface Stage {
  key: InvestigationStatus | 'TERMINAL'
  label: string
  state: StageState
  terminal?: 'REJECTED' | 'FAILED'
}

function lastReachedStage(inv: Investigation): InvestigationStatus {
  if (inv.dispatch) return 'DISPATCHING_ISSUE'
  if (inv.report) return 'AWAITING_APPROVAL'
  const evidence = inv.evidence ?? []
  if (evidence.some((e) => e.evidence_type === 'SCHEMA_DIFF')) return 'ANALYZING'
  if (evidence.some((e) => e.evidence_type === 'HTTP_PROBE')) return 'PROBING_API'
  if (evidence.some((e) => e.evidence_type === 'OPENAPI_CONTRACT')) return 'INSPECTING_SPEC'
  if (inv.plan) return 'PLANNING'
  return 'CREATED'
}

function specSkipped(inv: Investigation) {
  if (inv.evidence?.some((e) => e.evidence_type === 'OPENAPI_CONTRACT')) return false
  if (!inv.openapi_url) return true
  return Boolean(inv.steps?.some((s) => s.status === 'SKIPPED' && /spec|openapi/i.test(s.step_name ?? '')))
}

export function buildStages(inv: Investigation): Stage[] {
  const terminal = inv.status === 'REJECTED' || inv.status === 'FAILED' ? inv.status : null
  const anchor = terminal ? lastReachedStage(inv) : inv.status
  const anchorIdx = Math.max(0, PIPELINE.indexOf(anchor))
  const skipSpec = specSkipped(inv)
  const visible = terminal ? PIPELINE.slice(0, anchorIdx + 1) : PIPELINE

  const stages: Stage[] = visible.map((key, idx) => {
    let state: StageState
    if (key === 'INSPECTING_SPEC' && skipSpec && (idx < anchorIdx || anchorIdx === idx)) state = 'skipped'
    else if (idx < anchorIdx) state = 'done'
    else if (idx === anchorIdx) state = terminal ? (terminal === 'FAILED' ? 'halted' : 'done') : inv.status === 'ISSUE_CREATED' ? 'done' : 'current'
    else state = key === 'INSPECTING_SPEC' && skipSpec ? 'skipped' : 'upcoming'
    return { key, label: STAGE_SHORT_LABEL[key], state }
  })

  if (terminal) {
    stages.push({ key: 'TERMINAL', label: STATUS_LABEL[terminal], state: 'current', terminal })
  }
  return stages
}

function Node({ stage, status }: { stage: Stage; status: InvestigationStatus }) {
  const base = 'flex size-7 items-center justify-center rounded-full border-2 transition-colors'
  if (stage.terminal === 'FAILED')
    return (
      <span className={cn(base, 'border-danger bg-danger text-danger-foreground')}>
        <X className="size-4" aria-hidden />
      </span>
    )
  if (stage.terminal === 'REJECTED')
    return (
      <span className={cn(base, 'border-muted-foreground bg-muted-foreground text-card')}>
        <Ban className="size-3.5" aria-hidden />
      </span>
    )
  switch (stage.state) {
    case 'done':
      return (
        <span className={cn(base, 'border-primary bg-primary text-primary-foreground')}>
          {stage.key === 'ISSUE_CREATED' ? <CircleCheckBig className="size-4" aria-hidden /> : <Check className="size-3.5" aria-hidden />}
        </span>
      )
    case 'current':
      if (status === 'AWAITING_APPROVAL')
        return (
          <span className={cn(base, 'animate-pulse-ring border-attention bg-attention text-attention-foreground')}>
            <Eye className="size-3.5" aria-hidden />
          </span>
        )
      return (
        <span className={cn(base, 'border-primary bg-card text-primary')}>
          {isRunning(status) ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <span className="size-2 rounded-full bg-primary" />}
        </span>
      )
    case 'halted':
      return (
        <span className={cn(base, 'border-danger bg-danger-soft text-danger')}>
          <span className="size-2 rounded-full bg-danger" />
        </span>
      )
    case 'skipped':
      return (
        <span className={cn(base, 'border-dashed border-input bg-muted text-muted-foreground')}>
          <Minus className="size-3.5" aria-hidden />
        </span>
      )
    default:
      return <span className={cn(base, 'border-input bg-card')} />
  }
}

const stateText: Record<StageState, string> = {
  done: 'completed',
  current: 'current stage',
  skipped: 'skipped',
  upcoming: 'not started',
  halted: 'stopped here',
}

export function PipelineProgress({ investigation }: { investigation: Investigation }) {
  const stages = buildStages(investigation)
  return (
    <nav aria-label="Investigation pipeline" className="scrollbar-thin overflow-x-auto">
      <ol className="flex min-w-max items-start px-1 pt-1 pb-2">
        {stages.map((stage, i) => {
          const next = stages[i + 1]
          const lineDone = stage.state === 'done' || stage.state === 'skipped'
          const isCurrent = stage.state === 'current'
          return (
            <li
              key={stage.key}
              className="flex items-start"
              aria-current={isCurrent ? 'step' : undefined}
            >
              <div className="flex w-16 flex-col items-center gap-1.5 lg:w-[4.5rem]">
                <Node stage={stage} status={investigation.status} />
                <span
                  className={cn(
                    'text-center text-[11px] leading-tight',
                    stage.state === 'upcoming' && 'text-muted-foreground',
                    stage.state === 'skipped' && 'text-muted-foreground line-through decoration-muted-foreground/50',
                    stage.state === 'done' && 'text-foreground',
                    isCurrent && 'font-semibold text-foreground',
                    isCurrent && investigation.status === 'AWAITING_APPROVAL' && 'text-attention',
                    stage.terminal === 'FAILED' && 'text-danger',
                    stage.state === 'halted' && 'text-danger',
                  )}
                >
                  {stage.label}
                  <span className="sr-only">, {stage.terminal ? stage.terminal.toLowerCase() : stateText[stage.state]}</span>
                </span>
              </div>
              {next && (
                <span
                  aria-hidden
                  className={cn(
                    'mt-3.5 h-0.5 w-3 lg:w-5',
                    lineDone ? 'bg-primary' : 'bg-border',
                    next.terminal === 'FAILED' && 'bg-danger/50',
                  )}
                />
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
