import { ArrowDownToLine, Link2 } from 'lucide-react'
import { Card, SectionHeading } from '@/components/ui/primitives'
import { ConfidenceChip, HypothesisTag, SeverityBadge, VerifiedTag } from '@/components/badges'
import { shortHash } from '@/lib/format'
import type { Evidence, Report } from '@/types'

function evidenceLabel(e: Evidence | undefined, id: string) {
  if (!e) return `#${id.slice(0, 8)}`
  if (e.evidence_type === 'HTTP_PROBE') {
    const d = e.evidence_data
    return `${d?.method ?? ''} ${d?.status_code ?? d?.outcome ?? ''}`.trim() || 'probe'
  }
  if (e.evidence_type === 'OPENAPI_CONTRACT') return 'contract'
  return 'schema diff'
}

export function BugReport({
  report,
  evidence,
  onJumpToEvidence,
}: {
  report: Report
  evidence?: Evidence[] | null
  onJumpToEvidence: (id: string) => void
}) {
  const verified = report.verified_findings ?? []
  const hypotheses = report.hypotheses ?? []
  const byId = new Map((evidence ?? []).map((e) => [e.id, e]))

  return (
    <section aria-labelledby="report-heading" className="flex flex-col gap-3">
      <SectionHeading id="report-heading" title="Bug report" description="Written by the agent from the evidence above." />
      <Card className="flex flex-col gap-5 p-4 md:p-5">
        <header className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={report.severity} />
          </div>
          <h3 className="text-lg font-semibold leading-snug text-balance">{report.title ?? 'Untitled report'}</h3>
          {report.summary && <p className="text-sm leading-relaxed text-foreground text-pretty">{report.summary}</p>}
        </header>

        <div className="grid gap-3 md:grid-cols-2">
          <div className="flex flex-col gap-2 rounded-lg border border-verified-border bg-verified-soft p-3">
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-sm font-semibold text-verified">Verified findings</h4>
              <VerifiedTag />
            </div>
            {verified.length === 0 ? (
              <p className="text-sm text-muted-foreground">No verified findings.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {verified.map((f, i) => (
                  <li key={i} className="flex flex-col gap-1.5 rounded-md border border-verified-border bg-card p-2.5">
                    <p className="text-sm text-foreground text-pretty">{f.statement ?? ''}</p>
                    {(f.evidence_ids ?? []).length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Link2 className="size-3 text-verified" aria-hidden />
                        {(f.evidence_ids ?? []).map((id) => (
                          <button
                            key={id}
                            type="button"
                            onClick={() => onJumpToEvidence(id)}
                            className="inline-flex items-center gap-1 rounded-sm border border-verified-border px-1.5 py-0.5 font-mono text-[11px] text-verified hover:bg-verified-soft"
                          >
                            <ArrowDownToLine className="size-3" aria-hidden />
                            <span className="sr-only">Jump to evidence </span>
                            {evidenceLabel(byId.get(id), id)}
                          </button>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-hypothesis-border bg-hypothesis-soft p-3">
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-sm font-semibold text-hypothesis">Hypotheses</h4>
              <HypothesisTag />
            </div>
            {hypotheses.length === 0 ? (
              <p className="text-sm text-muted-foreground">No hypotheses.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {hypotheses.map((h, i) => (
                  <li key={i} className="flex items-start justify-between gap-3 rounded-md border border-dashed border-hypothesis-border bg-card p-2.5">
                    <p className="text-sm text-foreground text-pretty">{h.statement ?? ''}</p>
                    <ConfidenceChip confidence={h.confidence} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {(report.reproduction_steps ?? []).length > 0 && (
          <div className="flex flex-col gap-1.5">
            <h4 className="text-sm font-semibold">Reproduction steps</h4>
            <ol className="flex list-decimal flex-col gap-1 pl-5 text-sm marker:font-mono marker:text-muted-foreground">
              {(report.reproduction_steps ?? []).map((s, i) => (
                <li key={i} className="text-pretty">{s}</li>
              ))}
            </ol>
          </div>
        )}

        <div className="grid gap-3 md:grid-cols-2">
          <div className="flex flex-col gap-1 rounded-md border bg-background p-3">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Expected</h4>
            <p className="text-sm text-pretty">{report.expected_behavior ?? '—'}</p>
          </div>
          <div className="flex flex-col gap-1 rounded-md border border-danger/30 bg-danger-soft p-3">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-danger">Actual</h4>
            <p className="text-sm text-pretty">{report.actual_behavior ?? '—'}</p>
          </div>
        </div>

        {(report.next_steps ?? []).length > 0 && (
          <div className="flex flex-col gap-1.5">
            <h4 className="text-sm font-semibold">Next steps</h4>
            <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
              {(report.next_steps ?? []).map((s, i) => (
                <li key={i} className="text-pretty">{s}</li>
              ))}
            </ul>
          </div>
        )}

        <footer className="flex flex-wrap gap-x-4 gap-y-1 border-t pt-3 font-mono text-[11px] text-muted-foreground">
          <span>version {report.version}</span>
          <span title={report.report_hash}>hash {shortHash(report.report_hash)}</span>
        </footer>
      </Card>
    </section>
  )
}
