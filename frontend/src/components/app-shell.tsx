import { useState } from 'react'
import { Link, Outlet } from 'react-router-dom'
import { FlaskConical, KeyRound, X } from 'lucide-react'
import { USE_MOCK } from '@/api/config'
import { dismissNotice, isNoticeDismissed } from '@/lib/token-storage'

function StorageNotice() {
  const [hidden, setHidden] = useState(() => isNoticeDismissed())
  if (hidden) return null
  return (
    <div role="note" className="border-b bg-primary-soft">
      <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-2 text-sm text-primary md:px-6">
        <KeyRound className="size-4 shrink-0" aria-hidden />
        <p className="flex-1">Access to this investigation is stored in this browser only.</p>
        <button
          type="button"
          onClick={() => {
            dismissNotice()
            setHidden(true)
          }}
          className="rounded-sm p-1 hover:bg-primary/10"
          aria-label="Dismiss notice"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
    </div>
  )
}

export function AppShell() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-20 border-b bg-card/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-4 md:px-6">
          <Link to="/" className="flex items-center gap-2 font-semibold text-foreground">
            <span className="flex size-7 items-center justify-center rounded-md bg-foreground font-mono text-xs font-bold text-card">
              {'>_'}
            </span>
            <span>Triage</span>
            <span className="hidden text-sm font-normal text-muted-foreground sm:inline">API incident agent</span>
          </Link>
          {USE_MOCK && (
            <span className="inline-flex items-center gap-1.5 rounded-sm border border-hypothesis-border bg-hypothesis-soft px-2 py-1 text-xs font-medium text-hypothesis">
              <FlaskConical className="size-3.5" aria-hidden /> Mock mode
            </span>
          )}
        </div>
      </header>
      <StorageNotice />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6 md:py-8">
        <Outlet />
      </main>
    </div>
  )
}
