import { Bot, CircleCheck, Eye, Loader2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { STATUS_LABEL, isRunning, statusTone, type Tone } from '@/lib/status'
import { humanize } from '@/lib/format'
import type { Confidence, InvestigationStatus, Severity } from '@/types'

const toneClass: Record<Tone, string> = {
  neutral: 'bg-muted text-foreground border-border',
  running: 'bg-primary-soft text-primary border-primary/25',
  attention: 'bg-attention text-attention-foreground border-attention animate-pulse-ring',
  success: 'bg-verified-soft text-verified border-verified-border',
  danger: 'bg-danger-soft text-danger border-danger/30',
  warning: 'bg-hypothesis-soft text-hypothesis border-hypothesis-border',
  muted: 'bg-muted text-muted-foreground border-border',
}

export function Pill({
  tone = 'neutral',
  className,
  children,
  title,
}: {
  tone?: Tone
  className?: string
  children: React.ReactNode
  title?: string
}) {
  return (
    <span
      title={title}
      className={cn(
        'inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 py-0.5 text-xs font-medium leading-none',
        toneClass[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: InvestigationStatus }) {
  const known = STATUS_LABEL[status] !== undefined
  return (
    <Pill tone={known ? statusTone(status) : 'neutral'}>
      {isRunning(status) && <Loader2 className="size-3 animate-spin" aria-hidden />}
      {status === 'AWAITING_APPROVAL' && <Eye className="size-3" aria-hidden />}
      {known ? STATUS_LABEL[status] : humanize(status)}
    </Pill>
  )
}

const severityClass: Record<Severity, string> = {
  LOW: 'bg-muted text-muted-foreground border-border',
  MEDIUM: 'bg-hypothesis-soft text-hypothesis border-hypothesis-border',
  HIGH: 'bg-danger-soft text-danger border-danger/30',
  CRITICAL: 'bg-danger text-danger-foreground border-danger',
}

export function SeverityBadge({ severity }: { severity?: Severity | null }) {
  if (!severity) return null
  const cls = severityClass[severity] ?? severityClass.LOW
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1 rounded-sm border px-1.5 py-0.5 font-mono text-[11px] font-semibold uppercase leading-none tracking-wide',
        cls,
      )}
    >
      <span className="sr-only">Severity </span>
      {severity}
    </span>
  )
}

export function ConfidenceChip({ confidence }: { confidence?: Confidence }) {
  const level = confidence ?? 'LOW'
  const bars = level === 'HIGH' ? 3 : level === 'MEDIUM' ? 2 : 1
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-sm border border-hypothesis-border bg-card px-1.5 py-0.5 font-mono text-[11px] font-semibold uppercase leading-none text-hypothesis">
      <span className="flex items-end gap-px" aria-hidden>
        {[1, 2, 3].map((i) => (
          <span
            key={i}
            className={cn('w-0.5 rounded-full', i <= bars ? 'bg-hypothesis' : 'bg-hypothesis-border')}
            style={{ height: 3 + i * 2 }}
          />
        ))}
      </span>
      <span className="sr-only">Confidence </span>
      {level}
    </span>
  )
}

export function VerifiedTag({ label = 'Verified by tools' }: { label?: string }) {
  return (
    <Pill tone="success">
      <CircleCheck className="size-3" aria-hidden />
      {label}
    </Pill>
  )
}

export function HypothesisTag() {
  return (
    <Pill tone="warning">
      <Bot className="size-3" aria-hidden />
      AI hypothesis, unverified
    </Pill>
  )
}

export function StatusCodeBadge({ code }: { code?: number | null }) {
  if (code === null || code === undefined) return <Pill tone="muted">no status</Pill>
  const cls =
    code >= 500
      ? 'bg-danger text-danger-foreground border-danger'
      : code >= 400
        ? 'bg-hypothesis-soft text-hypothesis border-hypothesis-border'
        : code >= 300
          ? 'bg-primary-soft text-primary border-primary/25'
          : 'bg-verified-soft text-verified border-verified-border'
  return (
    <span className={cn('inline-flex items-center rounded-sm border px-1.5 py-0.5 font-mono text-xs font-semibold leading-none', cls)}>
      <span className="sr-only">HTTP status </span>
      {code}
    </span>
  )
}
