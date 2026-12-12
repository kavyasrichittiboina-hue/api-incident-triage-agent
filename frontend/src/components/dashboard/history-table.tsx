import { useSyncExternalStore } from 'react'
import { Link } from 'react-router-dom'
import { History, Trash2 } from 'lucide-react'
import { useInvestigationData } from '@/hooks/use-investigation'
import { listStoredInvestigations, removeStoredInvestigation, subscribeToStorage } from '@/lib/token-storage'
import { displayTitle } from '@/lib/format'
import { toUserMessage } from '@/api/errors'
import { Card, SectionHeading, Skeleton } from '@/components/ui/primitives'
import { Pill, SeverityBadge, StatusBadge } from '@/components/badges'
import { EmptyState, RelativeTime } from '@/components/common'
import { Button } from '@/components/ui/button'
import type { StoredInvestigation } from '@/types'

let cachedRaw = ''
let cachedList: StoredInvestigation[] = []
function getSnapshot() {
  const list = listStoredInvestigations()
  const raw = JSON.stringify(list.map((i) => [i.id, i.title, i.created_at]))
  if (raw !== cachedRaw) {
    cachedRaw = raw
    cachedList = list
  }
  return cachedList
}

function HistoryRow({ item }: { item: StoredInvestigation }) {
  const { data, error, isLoading } = useInvestigationData(item.id, { poll: true })
  const unavailable = error?.isNotFound
  const href = `/investigations/${encodeURIComponent(item.id)}`
  const title = data ? displayTitle(data.title, data.prompt) : item.title || 'Untitled investigation'

  return (
    <tr className="align-middle hover:bg-muted/40">
      <td className="max-w-0 px-3 py-2.5">
        {unavailable ? (
          <span className="block truncate text-muted-foreground line-through" title={title}>
            {title}
          </span>
        ) : (
          <Link to={href} className="block truncate font-medium text-foreground hover:text-primary hover:underline" title={title}>
            {title}
          </Link>
        )}
      </td>
      <td className="px-3 py-2.5">
        {isLoading && !data ? (
          <Skeleton className="h-5 w-24" />
        ) : unavailable ? (
          <Pill tone="muted">Unavailable</Pill>
        ) : error ? (
          <span className="text-xs text-danger" title={toUserMessage(error)}>
            Couldn&apos;t load
          </span>
        ) : data ? (
          <StatusBadge status={data.status} />
        ) : null}
      </td>
      <td className="px-3 py-2.5">{data?.report ? <SeverityBadge severity={data.report.severity ?? data.severity} /> : null}</td>
      <td className="whitespace-nowrap px-3 py-2.5 text-sm text-muted-foreground">
        <RelativeTime value={data?.created_at ?? item.created_at} />
      </td>
      <td className="w-10 px-2 py-2.5 text-right">
        {unavailable && (
          <Button
            variant="ghost"
            size="icon"
            onClick={() => removeStoredInvestigation(item.id)}
            aria-label={`Remove ${title} from history`}
            title="Remove from this browser"
          >
            <Trash2 aria-hidden />
          </Button>
        )}
      </td>
    </tr>
  )
}

export function HistoryTable() {
  const items = useSyncExternalStore(subscribeToStorage, getSnapshot)
  return (
    <section aria-labelledby="history-heading" className="flex flex-col gap-3">
      <SectionHeading
        id="history-heading"
        title="History"
        description="Investigations started from this browser."
      />
      {items.length === 0 ? (
        <EmptyState
          icon={History}
          title="No investigations yet"
          description="Start one above. Investigations you create here are listed in this browser only."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] table-fixed text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">Title</th>
                  <th scope="col" className="w-44 px-3 py-2 font-medium">Status</th>
                  <th scope="col" className="w-24 px-3 py-2 font-medium">Severity</th>
                  <th scope="col" className="w-28 px-3 py-2 font-medium">Created</th>
                  <th scope="col" className="w-10 px-2 py-2">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {items.map((item) => (
                  <HistoryRow key={item.id} item={item} />
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </section>
  )
}
