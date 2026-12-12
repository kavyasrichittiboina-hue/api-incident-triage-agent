import { useEffect } from 'react'
import { NewInvestigationForm } from '@/components/dashboard/new-investigation-form'
import { HistoryTable } from '@/components/dashboard/history-table'

export function DashboardPage() {
  useEffect(() => {
    document.title = 'Triage — API Incident Triage Agent'
  }, [])
  return (
    <div className="flex flex-col gap-10">
      <section aria-labelledby="new-heading" className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <h1 id="new-heading" className="text-2xl font-semibold tracking-tight text-balance">
            New investigation
          </h1>
          <p className="max-w-2xl text-sm leading-relaxed text-muted-foreground text-pretty">
            The agent plans an investigation, probes your API, checks it against the OpenAPI contract, and drafts a bug
            report. Tool-observed facts and AI guesses are kept apart.
          </p>
        </div>
        <NewInvestigationForm />
      </section>
      <HistoryTable />
    </div>
  )
}
