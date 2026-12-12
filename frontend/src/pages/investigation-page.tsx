import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Eye, OctagonAlert, SearchX } from 'lucide-react'
import { useInvestigation } from '@/hooks/use-investigation'
import { getStoredInvestigation } from '@/lib/token-storage'
import { displayTitle } from '@/lib/format'
import { isRunning } from '@/lib/status'
import { toUserMessage } from '@/api/errors'
import { Card, Skeleton } from '@/components/ui/primitives'
import { SeverityBadge, StatusBadge } from '@/components/badges'
import { EmptyState, ErrorState, RelativeTime } from '@/components/common'
import { PipelineProgress } from '@/components/investigation/pipeline-progress'
import { PlanSection, StepsSection } from '@/components/investigation/plan-and-steps'
import { LiveTimeline } from '@/components/investigation/live-timeline'
import { EvidenceViewer } from '@/components/investigation/evidence-viewer'
import { BugReport } from '@/components/investigation/bug-report'
import { ApprovalPanel } from '@/components/investigation/approval-panel'
import { buttonVariants } from '@/components/ui/button'

function BackLink() {
  return (
    <Link to="/" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> All investigations
    </Link>
  )
}

function DetailSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading investigation">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-7 w-2/3" />
        <Skeleton className="h-5 w-64" />
      </div>
      <Skeleton className="h-16" />
      <Skeleton className="h-40" />
      <div className="grid gap-3 md:grid-cols-2">
        <Skeleton className="h-40" />
        <Skeleton className="h-40" />
      </div>
    </div>
  )
}

export function InvestigationPage() {
  const { id = '' } = useParams()
  const stored = getStoredInvestigation(id)
  const { data, error, isLoading, mutate, events, streamState } = useInvestigation(id)
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const highlightTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    if (data) document.title = `${displayTitle(data.title, data.prompt)} · Triage`
  }, [data])

  useEffect(() => () => {
    if (highlightTimer.current) clearTimeout(highlightTimer.current)
  }, [])

  const jumpToEvidence = useCallback((evidenceId: string) => {
    const el = document.getElementById(`evidence-${evidenceId}`)
    if (!el) return
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    el.focus({ preventScroll: true })
    setHighlighted(evidenceId)
    if (highlightTimer.current) clearTimeout(highlightTimer.current)
    highlightTimer.current = setTimeout(() => setHighlighted(null), 2000)
  }, [])

  if (!stored) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <EmptyState
          icon={SearchX}
          title="No access to this investigation"
          description="Access is stored in the browser that started it. Open it there, or start a new investigation."
          action={<Link to="/" className={buttonVariants({ variant: 'outline', size: 'sm' })}>Go to dashboard</Link>}
        />
      </div>
    )
  }

  if (!data && isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <DetailSkeleton />
      </div>
    )
  }

  if (!data) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        {error?.isNotFound ? (
          <EmptyState icon={SearchX} title="Investigation unavailable" description="It may have been deleted, or the stored access is no longer valid." />
        ) : (
          <ErrorState message={error ? toUserMessage(error) : 'Something went wrong.'} onRetry={() => void mutate()} />
        )}
      </div>
    )
  }

  const running = isRunning(data.status) || data.status === 'CREATED'
  const severity = data.report?.severity ?? data.severity
  const showApproval = Boolean(data.report) &&
    ['AWAITING_APPROVAL', 'APPROVED', 'DISPATCHING_ISSUE', 'ISSUE_CREATED', 'REJECTED'].includes(data.status)

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-4">
        <BackLink />
        <header className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold tracking-tight text-balance">{displayTitle(data.title, data.prompt)}</h1>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted-foreground">
            <StatusBadge status={data.status} />
            {data.report && <SeverityBadge severity={severity} />}
            <span>
              Created <RelativeTime value={data.created_at} className="text-foreground" />
            </span>
            {data.target_base_url && <span className="break-all font-mono text-xs">{data.target_base_url}</span>}
          </div>
          {data.prompt && data.title && (
            <p className="max-w-3xl border-l-2 pl-3 text-sm leading-relaxed text-muted-foreground text-pretty">{data.prompt}</p>
          )}
          {data.status === 'FAILED' && (
            <div role="alert" className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft p-3 text-sm text-danger">
              <OctagonAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
              <div className="flex flex-col gap-0.5">
                <p className="font-medium">The investigation failed</p>
                <p>{data.failure_reason || 'No reason was given.'}</p>
              </div>
            </div>
          )}
          {data.status === 'AWAITING_APPROVAL' && (
            <a
              href="#approval"
              className="flex w-fit items-center gap-2 rounded-md bg-attention px-3 py-2 text-sm font-medium text-attention-foreground hover:bg-attention/90"
            >
              <Eye className="size-4" aria-hidden /> The report is ready. Review and approve the GitHub issue
            </a>
          )}
        </header>
        <Card className="px-3 pt-3 pb-1">
          <PipelineProgress investigation={data} />
        </Card>
      </div>

      <div className="grid gap-8 lg:grid-cols-2">
        <PlanSection plan={data.plan} running={running} />
        <StepsSection steps={data.steps} running={running} />
      </div>

      <LiveTimeline events={events} streamState={streamState} />

      <EvidenceViewer evidence={data.evidence} running={running} highlightedId={highlighted} />

      {data.report ? (
        <BugReport report={data.report} evidence={data.evidence} onJumpToEvidence={jumpToEvidence} />
      ) : running ? (
        <Card className="flex flex-col gap-2 p-4" aria-label="Report pending">
          <p className="text-sm font-medium">Bug report</p>
          <p className="text-sm text-muted-foreground">The report appears here once the agent has analyzed the evidence.</p>
        </Card>
      ) : null}

      {showApproval && <ApprovalPanel investigation={data} />}
    </div>
  )
}
