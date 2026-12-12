import { CircleCheck, CircleDashed, CircleMinus, CircleX, Info, Loader2 } from 'lucide-react'
import { Card, SectionHeading, Skeleton } from '@/components/ui/primitives'
import { EmptyState } from '@/components/common'
import { durationBetween, formatDurationMs } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ExecutionStep, Plan, StepStatus } from '@/types'

export function PlanSection({ plan, running }: { plan?: Plan | null; running: boolean }) {
  const steps = plan?.steps ?? []
  return (
    <section aria-labelledby="plan-heading" className="flex flex-col gap-3">
      <SectionHeading id="plan-heading" title="Plan" description="What the agent intends to check, and why." />
      {plan?.used_fallback && (
        <div role="note" className="flex items-start gap-2 rounded-md border border-hypothesis-border bg-hypothesis-soft px-3 py-2 text-sm text-hypothesis">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          AI planning was unavailable, so a safe default plan was used.
        </div>
      )}
      {!plan ? (
        running ? (
          <Card className="flex flex-col gap-2 p-3">
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-5 w-1/2" />
            <Skeleton className="h-5 w-3/5" />
          </Card>
        ) : (
          <EmptyState title="No plan recorded" description="The agent did not produce a plan for this investigation." />
        )
      ) : steps.length === 0 ? (
        <EmptyState title="The plan has no steps" />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="w-8 px-3 py-2 font-medium">#</th>
                  <th scope="col" className="px-3 py-2 font-medium">Tool</th>
                  <th scope="col" className="px-3 py-2 font-medium">Request</th>
                  <th scope="col" className="px-3 py-2 font-medium">Purpose</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {steps.map((s, i) => (
                  <tr key={i} className="align-top">
                    <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{i + 1}</td>
                    <td className="px-3 py-2 font-mono text-xs">{s.tool ?? '—'}</td>
                    <td className="px-3 py-2 font-mono text-xs whitespace-nowrap">
                      <span className="font-semibold">{s.method ?? ''}</span> {s.path ?? ''}
                    </td>
                    <td className="px-3 py-2 text-foreground text-pretty">{s.purpose ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </section>
  )
}

const stepIcon: Record<StepStatus, { Icon: React.ComponentType<{ className?: string }>; cls: string; label: string }> = {
  PENDING: { Icon: CircleDashed, cls: 'text-muted-foreground', label: 'Pending' },
  RUNNING: { Icon: Loader2, cls: 'text-primary animate-spin', label: 'Running' },
  COMPLETED: { Icon: CircleCheck, cls: 'text-verified', label: 'Completed' },
  FAILED: { Icon: CircleX, cls: 'text-danger', label: 'Failed' },
  SKIPPED: { Icon: CircleMinus, cls: 'text-muted-foreground', label: 'Skipped' },
}

export function StepsSection({ steps, running }: { steps?: ExecutionStep[] | null; running: boolean }) {
  const ordered = [...(steps ?? [])].sort((a, b) => (a.step_order ?? 0) - (b.step_order ?? 0))
  return (
    <section aria-labelledby="steps-heading" className="flex flex-col gap-3">
      <SectionHeading id="steps-heading" title="Execution steps" description="Each tool call the agent has run so far." />
      {ordered.length === 0 ? (
        running ? (
          <Card className="flex items-center gap-2 p-3 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Waiting for the first step…
          </Card>
        ) : (
          <EmptyState title="No steps ran" />
        )
      ) : (
        <Card>
          <ol className="divide-y" aria-live="polite">
            {ordered.map((s) => {
              const meta = stepIcon[s.status ?? 'PENDING'] ?? stepIcon.PENDING
              const dur = durationBetween(s.started_at, s.completed_at)
              return (
                <li key={s.id} className={cn('flex items-start gap-3 px-3 py-2.5', s.status === 'SKIPPED' && 'opacity-70')}>
                  <meta.Icon className={cn('mt-0.5 size-4 shrink-0', meta.cls)} aria-hidden />
                  <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                      <span className="font-mono text-xs font-medium text-foreground">
                        <span className="sr-only">{meta.label}: </span>
                        {s.step_name ?? 'Unnamed step'}
                      </span>
                      {dur !== null && <span className="font-mono text-xs text-muted-foreground">{formatDurationMs(dur)}</span>}
                    </div>
                    {s.progress_message && (
                      <p className={cn('text-sm text-pretty', s.status === 'FAILED' ? 'text-danger' : 'text-muted-foreground')}>
                        {s.progress_message}
                      </p>
                    )}
                  </div>
                </li>
              )
            })}
          </ol>
        </Card>
      )}
    </section>
  )
}
