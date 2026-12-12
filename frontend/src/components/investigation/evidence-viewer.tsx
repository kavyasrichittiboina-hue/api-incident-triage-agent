import { CircleCheck, FileJson, Globe, ScanSearch } from 'lucide-react'
import { Card, SectionHeading, Skeleton } from '@/components/ui/primitives'
import { Pill, StatusCodeBadge } from '@/components/badges'
import { CodeBlock, Collapsible, EmptyState, RedactableText, RelativeTime } from '@/components/common'
import { formatDurationMs, humanize, safeStringify } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { Tone } from '@/lib/status'
import type { Evidence, EvidenceType, HttpProbeData, OpenApiContractData, SchemaDiffData } from '@/types'

const GROUPS: { type: EvidenceType; title: string; Icon: React.ComponentType<{ className?: string }> }[] = [
  { type: 'HTTP_PROBE', title: 'HTTP probes', Icon: Globe },
  { type: 'OPENAPI_CONTRACT', title: 'OpenAPI contract', Icon: FileJson },
  { type: 'SCHEMA_DIFF', title: 'Schema diff', Icon: ScanSearch },
]

function EvidenceShell({
  evidence,
  highlighted,
  children,
}: {
  evidence: Evidence
  highlighted: boolean
  children: React.ReactNode
}) {
  return (
    <Card
      id={`evidence-${evidence.id}`}
      tabIndex={-1}
      className={cn(
        'scroll-mt-24 flex flex-col gap-3 p-3 transition-shadow',
        highlighted && 'ring-2 ring-verified ring-offset-2 ring-offset-background',
      )}
    >
      {children}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-2">
          <Pill tone="success">
            <CircleCheck className="size-3" aria-hidden /> Tool-observed
          </Pill>
          <span>
            source: <span className="font-mono text-foreground">{evidence.source_tool ?? 'unknown'}</span>
          </span>
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="font-mono">#{evidence.id.slice(0, 8)}</span>
          <RelativeTime value={evidence.created_at} />
        </span>
      </div>
    </Card>
  )
}

const probeOutcomeTone: Record<string, Tone> = { response: 'neutral', timeout: 'danger', blocked: 'warning', error: 'danger' }

function HttpProbeCard({ data }: { data: HttpProbeData }) {
  const headers = data.headers && typeof data.headers === 'object' ? Object.entries(data.headers) : []
  const body = typeof data.body_text === 'string' ? data.body_text : ''
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold">{data.method ?? '?'}</span>
        <span className="min-w-0 flex-1 break-all font-mono text-xs text-foreground">{data.url ?? 'unknown URL'}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusCodeBadge code={data.status_code} />
        <Pill tone={probeOutcomeTone[data.outcome ?? ''] ?? 'neutral'}>{data.outcome ?? 'unknown'}</Pill>
        <span className="font-mono text-xs text-muted-foreground">{formatDurationMs(data.duration_ms)}</span>
      </div>
      {data.error && <p className="rounded-md bg-danger-soft px-2.5 py-1.5 text-sm text-danger">{data.error}</p>}
      {headers.length > 0 && (
        <Collapsible
          label="Response headers"
          meta={<span className="text-muted-foreground">({headers.length})</span>}
          copyText={headers.map(([k, v]) => `${k}: ${v}`).join('\n')}
        >
          <table className="w-full text-xs">
            <tbody className="divide-y">
              {headers.map(([k, v]) => (
                <tr key={k} className="align-top">
                  <th scope="row" className="w-2/5 px-2.5 py-1 text-left font-mono font-medium text-muted-foreground">
                    {k}
                  </th>
                  <td className="break-all px-2.5 py-1 font-mono">
                    <RedactableText value={String(v)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Collapsible>
      )}
      {body && (
        <Collapsible
          label="Body preview"
          meta={data.body_truncated ? <Pill tone="warning">truncated</Pill> : undefined}
          copyText={body}
        >
          <CodeBlock text={body} />
          {data.body_truncated && (
            <p className="border-t px-3 py-1.5 text-[11px] text-muted-foreground">The agent stored only the first part of this body.</p>
          )}
        </Collapsible>
      )}
    </>
  )
}

const contractOutcomeTone: Record<string, Tone> = {
  ok: 'success',
  spec_unavailable: 'danger',
  spec_invalid: 'danger',
  endpoint_not_found: 'warning',
}

function ContractCard({ data }: { data: OpenApiContractData }) {
  const contract = data.contract ?? null
  const responses = contract?.responses && typeof contract.responses === 'object' ? Object.entries(contract.responses) : []
  const paths = Array.isArray(data.available_paths) ? data.available_paths : []
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{data.spec_title ?? 'Untitled spec'}</span>
        {data.spec_version && <span className="font-mono text-xs text-muted-foreground">v{data.spec_version}</span>}
        <Pill tone={contractOutcomeTone[data.outcome ?? ''] ?? 'neutral'}>{data.outcome ?? 'unknown'}</Pill>
      </div>
      {data.spec_url && <p className="break-all font-mono text-xs text-muted-foreground">{data.spec_url}</p>}
      {data.error && <p className="rounded-md bg-danger-soft px-2.5 py-1.5 text-sm text-danger">{data.error}</p>}
      {contract && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
          <dt className="text-muted-foreground">Matched path</dt>
          <dd className="font-mono text-xs">
            <span className="font-semibold">{contract.method ?? ''}</span> {contract.path_template ?? '—'}
          </dd>
          {contract.summary && (
            <>
              <dt className="text-muted-foreground">Summary</dt>
              <dd>{contract.summary}</dd>
            </>
          )}
          <dt className="text-muted-foreground">Documented</dt>
          <dd className="flex flex-wrap gap-1">
            {responses.length === 0 ? (
              <span className="text-muted-foreground">none</span>
            ) : (
              responses.map(([code, r]) => (
                <span key={code} title={r?.description ?? ''} className="rounded-sm border bg-muted px-1.5 py-0.5 font-mono text-xs">
                  {code}
                </span>
              ))
            )}
          </dd>
        </dl>
      )}
      {contract && <Collapsible label="Contract schema (JSON)" copyText={safeStringify(contract)}>
        <CodeBlock text={safeStringify(contract)} />
      </Collapsible>}
      {data.outcome === 'endpoint_not_found' && paths.length > 0 && (
        <Collapsible label="Available paths in spec" meta={<span className="text-muted-foreground">({paths.length})</span>} defaultOpen copyText={paths.join('\n')}>
          <ul className="flex flex-col gap-0.5 p-2.5 font-mono text-xs">
            {paths.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </Collapsible>
      )}
    </>
  )
}

function SchemaDiffCard({ data }: { data: SchemaDiffData }) {
  const findings = Array.isArray(data.findings) ? data.findings : []
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold">{data.method ?? '?'}</span>
        <span className="min-w-0 flex-1 break-all font-mono text-xs">{data.endpoint_url ?? 'unknown endpoint'}</span>
        <StatusCodeBadge code={data.status_code} />
      </div>
      {Array.isArray(data.documented_statuses) && data.documented_statuses.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Documented statuses: <span className="font-mono text-foreground">{data.documented_statuses.join(', ')}</span>
          {data.schema_checked === false && ' · body schema not checked'}
        </p>
      )}
      {data.conforms ? (
        <div className="flex items-center gap-2 rounded-md border border-verified-border bg-verified-soft px-3 py-2 text-sm font-medium text-verified">
          <CircleCheck className="size-4" aria-hidden /> Conforms to contract
        </div>
      ) : findings.length === 0 ? (
        <p className="text-sm text-muted-foreground">No findings were recorded.</p>
      ) : (
        <ul className="flex flex-col divide-y rounded-md border">
          {findings.map((f, i) => (
            <li key={i} className="flex flex-col gap-1 px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <Pill tone="danger" className="font-mono">{f.kind ?? 'finding'}</Pill>
                {f.path && <code className="rounded-sm bg-muted px-1.5 py-0.5 font-mono text-xs">{f.path}</code>}
              </div>
              {f.detail && <p className="text-sm text-foreground text-pretty">{f.detail}</p>}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function EvidenceBody({ evidence }: { evidence: Evidence }) {
  switch (evidence.evidence_type) {
    case 'HTTP_PROBE':
      return <HttpProbeCard data={evidence.evidence_data ?? {}} />
    case 'OPENAPI_CONTRACT':
      return <ContractCard data={evidence.evidence_data ?? {}} />
    case 'SCHEMA_DIFF':
      return <SchemaDiffCard data={evidence.evidence_data ?? {}} />
    default:
      return <CodeBlock text={safeStringify((evidence as { evidence_data?: unknown }).evidence_data)} />
  }
}

export function EvidenceViewer({
  evidence,
  running,
  highlightedId,
}: {
  evidence?: Evidence[] | null
  running: boolean
  highlightedId: string | null
}) {
  const items = evidence ?? []
  return (
    <section aria-labelledby="evidence-heading" className="flex flex-col gap-3">
      <SectionHeading
        id="evidence-heading"
        title="Evidence"
        description="Raw observations collected by tools. Nothing here is written by the AI."
      />
      {items.length === 0 ? (
        running ? (
          <div className="grid gap-3 md:grid-cols-2">
            <Skeleton className="h-36" />
            <Skeleton className="h-36" />
          </div>
        ) : (
          <EmptyState title="No evidence collected" description="The agent did not record any tool observations." />
        )
      ) : (
        <div className="flex flex-col gap-5">
          {GROUPS.map(({ type, title, Icon }) => {
            const group = items.filter((e) => e.evidence_type === type)
            if (group.length === 0) return null
            return (
              <div key={type} className="flex flex-col gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
                  <Icon className="size-4" aria-hidden />
                  {title}
                  <span className="font-mono text-xs">({group.length})</span>
                </h3>
                <div className="grid gap-3 lg:grid-cols-2">
                  {group.map((e) => (
                    <EvidenceShell key={e.id} evidence={e} highlighted={highlightedId === e.id}>
                      <EvidenceBody evidence={e} />
                    </EvidenceShell>
                  ))}
                </div>
              </div>
            )
          })}
          {items.some((e) => !GROUPS.some((g) => g.type === e.evidence_type)) && (
            <p className="text-xs text-muted-foreground">
              Some evidence has an unrecognized type ({humanize(String(items.find((e) => !GROUPS.some((g) => g.type === e.evidence_type))?.evidence_type))}) and is not shown.
            </p>
          )}
        </div>
      )}
    </section>
  )
}
