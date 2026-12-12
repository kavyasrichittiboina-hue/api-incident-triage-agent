import { useEffect, useId, useState, useSyncExternalStore } from 'react'
import { AlertTriangle, Check, ChevronRight, Copy, Inbox } from 'lucide-react'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import { formatAbsolute, formatRelative } from '@/lib/format'
import { Button } from '@/components/ui/button'

let nowTick = Date.now()
const nowSubscribers = new Set<() => void>()
setInterval(() => {
  nowTick = Date.now()
  nowSubscribers.forEach((fn) => fn())
}, 30_000)

function useNow() {
  return useSyncExternalStore(
    (cb) => {
      nowSubscribers.add(cb)
      return () => nowSubscribers.delete(cb)
    },
    () => nowTick,
  )
}

export function RelativeTime({ value, className }: { value?: string | null; className?: string }) {
  const now = useNow()
  if (!value) return <span className={className}>—</span>
  return (
    <time dateTime={value} title={formatAbsolute(value)} className={cn('cursor-help', className)}>
      {formatRelative(value, Math.max(now, Date.now()))}
    </time>
  )
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(t)
  }, [copied])
  return (
    <Button
      variant="ghost"
      size="sm"
      className="h-7 px-2 text-muted-foreground"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
        } catch {
          toast.error('Could not copy to the clipboard.')
        }
      }}
    >
      {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      <span>{copied ? 'Copied' : label}</span>
    </Button>
  )
}

/** Collapsed-by-default disclosure with a copy action for large payloads. */
export function Collapsible({
  label,
  meta,
  copyText,
  defaultOpen = false,
  children,
}: {
  label: string
  meta?: React.ReactNode
  copyText?: string
  defaultOpen?: boolean
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()
  return (
    <div className="rounded-md border bg-background/60">
      <div className="flex items-center justify-between gap-2 pr-1">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className="flex min-w-0 flex-1 items-center gap-1.5 px-2.5 py-1.5 text-left text-xs font-medium text-foreground"
        >
          <ChevronRight className={cn('size-3.5 shrink-0 transition-transform', open && 'rotate-90')} aria-hidden />
          <span className="truncate">{label}</span>
          {meta}
        </button>
        {copyText !== undefined && copyText !== '' && <CopyButton text={copyText} />}
      </div>
      {open && (
        <div id={id} className="border-t">
          {children}
        </div>
      )}
    </div>
  )
}

export function CodeBlock({ text, className }: { text: string; className?: string }) {
  return (
    <pre
      className={cn(
        'scrollbar-thin max-h-80 overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-relaxed text-foreground',
        className,
      )}
    >
      {text}
    </pre>
  )
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
}: {
  title: string
  description?: string
  icon?: React.ComponentType<{ className?: string }>
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed bg-card/60 px-6 py-10 text-center">
      <Icon className="size-6 text-muted-foreground" />
      <p className="text-sm font-medium text-foreground">{title}</p>
      {description && <p className="max-w-sm text-sm text-muted-foreground text-pretty">{description}</p>}
      {action}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-danger/30 bg-danger-soft p-4 sm:flex-row sm:items-center">
      <AlertTriangle className="size-5 shrink-0 text-danger" aria-hidden />
      <p className="flex-1 text-sm text-danger">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

/** Renders values verbatim; [REDACTED] markers are visually muted, never expanded. */
export function RedactableText({ value }: { value: string }) {
  if (!value.includes('[REDACTED]')) return <>{value}</>
  const parts = value.split('[REDACTED]')
  return (
    <>
      {parts.map((part, i) => (
        <span key={i}>
          {part}
          {i < parts.length - 1 && (
            <span className="rounded-sm bg-muted px-1 text-muted-foreground italic" title="Value redacted by the agent">
              [REDACTED]
            </span>
          )}
        </span>
      ))}
    </>
  )
}
