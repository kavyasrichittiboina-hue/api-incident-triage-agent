import { useId, useState } from 'react'
import { useSWRConfig } from 'swr'
import { toast } from 'sonner'
import { Ban, CircleCheckBig, ExternalLink, GitBranch, Loader2, ShieldCheck, TriangleAlert } from 'lucide-react'
import { submitApproval } from '@/api/client'
import { ApiError, toUserMessage } from '@/api/errors'
import { USE_MOCK } from '@/api/config'
import { mockReviseReport } from '@/api/mock'
import { investigationKey } from '@/hooks/use-investigation'
import { Button } from '@/components/ui/button'
import { Card, SectionHeading, Textarea } from '@/components/ui/primitives'
import { Pill } from '@/components/badges'
import { ConfirmDialog } from '@/components/confirm-dialog'
import { SafeMarkdown } from '@/components/safe-markdown'
import { shortHash } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ApprovalDecision, DispatchStatus, Investigation } from '@/types'

const DISPATCH_STEPS: { key: DispatchStatus; label: string }[] = [
  { key: 'PENDING', label: 'Queued' },
  { key: 'IN_PROGRESS', label: 'Creating issue' },
  { key: 'SUCCEEDED', label: 'Created' },
]

function DispatchProgress({ investigation }: { investigation: Investigation }) {
  const dispatch = investigation.dispatch
  if (!dispatch) {
    if (investigation.status === 'APPROVED')
      return (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Approval saved. Waiting for dispatch to start…
        </p>
      )
    return null
  }
  if (dispatch.status === 'FAILED') {
    return (
      <div role="alert" className="flex flex-col gap-1 rounded-md border border-danger/30 bg-danger-soft p-3 text-sm">
        <p className="flex items-center gap-2 font-medium text-danger">
          <TriangleAlert className="size-4" aria-hidden /> The GitHub issue could not be created
        </p>
        {dispatch.error && <p className="font-mono text-xs text-danger">{dispatch.error}</p>}
        <p className="text-foreground">The investigation and your approval are saved. Nothing was lost.</p>
      </div>
    )
  }
  if (dispatch.status === 'SUCCEEDED' && dispatch.issue_url) {
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-md border border-verified-border bg-verified-soft p-3">
        <Pill tone="success">
          <CircleCheckBig className="size-3" aria-hidden /> Created
        </Pill>
        <a
          href={dispatch.issue_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 break-all font-mono text-sm text-verified underline underline-offset-2"
        >
          {dispatch.issue_url}
          <ExternalLink className="size-3.5 shrink-0" aria-hidden />
        </a>
      </div>
    )
  }
  const currentIdx = DISPATCH_STEPS.findIndex((s) => s.key === dispatch.status)
  return (
    <ol className="flex flex-wrap items-center gap-2 text-sm" aria-label="Issue dispatch progress">
      {DISPATCH_STEPS.map((s, i) => {
        const done = i < currentIdx
        const current = i === currentIdx
        return (
          <li key={s.key} className="flex items-center gap-2" aria-current={current ? 'step' : undefined}>
            <span
              className={cn(
                'inline-flex items-center gap-1.5 rounded-sm border px-2 py-1 text-xs font-medium',
                done && 'border-primary/25 bg-primary-soft text-primary',
                current && 'border-primary bg-card text-primary',
                !done && !current && 'text-muted-foreground',
              )}
            >
              {current && <Loader2 className="size-3 animate-spin" aria-hidden />}
              {s.label}
            </span>
            {i < DISPATCH_STEPS.length - 1 && <span className="h-px w-4 bg-border" aria-hidden />}
          </li>
        )
      })}
    </ol>
  )
}

export function ApprovalPanel({ investigation }: { investigation: Investigation }) {
  const { mutate } = useSWRConfig()
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [comment, setComment] = useState('')
  const commentId = useId()

  const report = investigation.report
  const draft = investigation.issue_draft
  const repo = investigation.github_repo || draft?.repo || null
  const awaiting = investigation.status === 'AWAITING_APPROVAL'
  const canApprove = awaiting && Boolean(report) && Boolean(repo) && !busy
  const canReject = awaiting && Boolean(report) && !busy

  // Captured at render time so approval is bound to exactly what the human sees.
  const shownVersion = report?.version
  const shownHash = report?.report_hash

  async function decide(decision: ApprovalDecision) {
    if (shownVersion === undefined || !shownHash) return
    setBusy(true)
    try {
      const res = await submitApproval(investigation.id, {
        decision,
        report_version: shownVersion,
        report_hash: shownHash,
        ...(decision === 'REJECTED' && comment.trim() ? { comment: comment.trim().slice(0, 1000) } : {}),
      })
      toast.success(res.status === 'APPROVED' ? 'Approved. Creating the GitHub issue…' : 'Report rejected.')
      setRejecting(false)
      setComment('')
    } catch (error) {
      if (error instanceof ApiError && error.isConflict) {
        toast.warning('The report changed. Review the new version.')
      } else {
        toast.error(toUserMessage(error))
      }
    } finally {
      setConfirming(false)
      setBusy(false)
      void mutate(investigationKey(investigation.id))
    }
  }

  return (
    <section
      id="approval"
      aria-labelledby="approval-heading"
      className={cn(
        'scroll-mt-24 flex flex-col gap-3 rounded-xl p-0',
        awaiting && 'rounded-xl border-2 border-attention bg-attention-soft p-3 md:p-4',
      )}
    >
      <SectionHeading
        id="approval-heading"
        title={awaiting ? 'Your approval is needed' : 'GitHub issue'}
        description={
          awaiting
            ? 'Review the issue below. Nothing is sent to GitHub until you approve.'
            : 'The issue drafted from this report.'
        }
        aside={
          investigation.status === 'REJECTED' ? (
            <Pill tone="muted">
              <Ban className="size-3" aria-hidden /> Rejected
            </Pill>
          ) : investigation.status === 'ISSUE_CREATED' ? (
            <Pill tone="success">
              <CircleCheckBig className="size-3" aria-hidden /> Created
            </Pill>
          ) : undefined
        }
      />

      <Card className="flex flex-col gap-4 p-4">
        {!repo ? (
          <div className="flex items-start gap-2 rounded-md border border-dashed bg-muted/50 p-3 text-sm">
            <GitBranch className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            <div className="flex flex-col gap-0.5">
              <p className="font-medium">Add a repository to create an issue</p>
              <p className="text-muted-foreground">
                This investigation was started without a GitHub repository. The report above is still complete and viewable.
              </p>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Repository</dt>
              <dd className="font-mono text-xs leading-5">{repo}</dd>
              <dt className="text-muted-foreground">Title</dt>
              <dd className="font-medium">{draft?.title ?? report?.title ?? 'Untitled issue'}</dd>
              {report && (
                <>
                  <dt className="text-muted-foreground">Bound to</dt>
                  <dd className="font-mono text-xs leading-5 text-muted-foreground">
                    report v{report.version} · {shortHash(report.report_hash)}
                  </dd>
                </>
              )}
            </dl>
            {draft?.body_markdown ? (
              <div className="scrollbar-thin max-h-[28rem] overflow-y-auto rounded-md border bg-background p-4">
                <SafeMarkdown source={draft.body_markdown} />
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">The issue body has not been drafted yet.</p>
            )}
          </div>
        )}

        <DispatchProgress investigation={investigation} />

        {investigation.status === 'REJECTED' && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Ban className="size-4" aria-hidden /> This report was rejected. No issue was created.
          </p>
        )}

        {awaiting && (
          <div className="flex flex-col gap-3 border-t pt-4">
            {rejecting && (
              <div className="flex flex-col gap-1.5">
                <label htmlFor={commentId} className="text-sm font-medium">
                  Why are you rejecting this? <span className="font-normal text-muted-foreground">(optional)</span>
                </label>
                <Textarea
                  id={commentId}
                  rows={2}
                  maxLength={1000}
                  value={comment}
                  disabled={busy}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="For example: the 500 is expected during the maintenance window."
                />
              </div>
            )}
            <div className="flex flex-wrap items-center justify-end gap-2">
              {USE_MOCK && (
                <Button
                  variant="link"
                  size="sm"
                  className="mr-auto px-0 text-muted-foreground"
                  disabled={busy}
                  onClick={() => {
                    mockReviseReport(investigation.id)
                    toast.message('Mock: the report was revised in the background. Approving now returns 409.')
                  }}
                >
                  Simulate report revision (mock)
                </Button>
              )}
              {rejecting ? (
                <>
                  <Button variant="ghost" disabled={busy} onClick={() => setRejecting(false)}>
                    Cancel
                  </Button>
                  <Button variant="danger" disabled={!canReject} onClick={() => decide('REJECTED')}>
                    {busy && <Loader2 className="animate-spin" aria-hidden />}
                    Confirm rejection
                  </Button>
                </>
              ) : (
                <Button variant="outline" disabled={!canReject} onClick={() => setRejecting(true)}>
                  <Ban aria-hidden /> Reject
                </Button>
              )}
              {repo && (
                <Button variant="attention" disabled={!canApprove || rejecting} onClick={() => setConfirming(true)}>
                  {busy && !rejecting ? <Loader2 className="animate-spin" aria-hidden /> : <ShieldCheck aria-hidden />}
                  Approve and create issue
                </Button>
              )}
            </div>
          </div>
        )}
      </Card>

      <ConfirmDialog
        open={confirming}
        busy={busy}
        title="Create GitHub issue?"
        description={
          <>
            This will create an issue in <span className="font-mono text-foreground">{repo}</span>. The issue will contain the
            report shown above.
          </>
        }
        confirmLabel={busy ? 'Approving…' : 'Approve and create issue'}
        onCancel={() => setConfirming(false)}
        onConfirm={() => decide('APPROVED')}
      />
    </section>
  )
}
