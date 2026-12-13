const relativeFormatter = new Intl.RelativeTimeFormat('en', { numeric: 'auto', style: 'short' })
const absoluteFormatter = new Intl.DateTimeFormat('en', {
  dateStyle: 'medium',
  timeStyle: 'medium',
})
const clockFormatter = new Intl.DateTimeFormat('en', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

export function formatRelative(value: string | null | undefined, now = Date.now()): string {
  const d = parseDate(value)
  if (!d) return '—'
  const diffSec = Math.round((d.getTime() - now) / 1000)
  const abs = Math.abs(diffSec)
  if (abs < 10) return 'just now'
  if (abs < 60) return relativeFormatter.format(diffSec, 'second')
  if (abs < 3600) return relativeFormatter.format(Math.round(diffSec / 60), 'minute')
  if (abs < 86400) return relativeFormatter.format(Math.round(diffSec / 3600), 'hour')
  return relativeFormatter.format(Math.round(diffSec / 86400), 'day')
}

export function formatAbsolute(value: string | null | undefined): string {
  const d = parseDate(value)
  return d ? absoluteFormatter.format(d) : 'Unknown time'
}

export function formatClock(value: string | null | undefined): string {
  const d = parseDate(value)
  return d ? clockFormatter.format(d) : '--:--:--'
}

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`
  const m = Math.floor(ms / 60_000)
  const s = Math.round((ms % 60_000) / 1000)
  return `${m}m ${s}s`
}

export function durationBetween(
  start: string | null | undefined,
  end: string | null | undefined,
): number | null {
  const s = parseDate(start)
  const e = parseDate(end)
  if (!s || !e) return null
  return Math.max(0, e.getTime() - s.getTime())
}

export function shortHash(hash: string | null | undefined): string {
  return hash ? hash.slice(0, 8) : '—'
}

export function truncate(text: string | null | undefined, max: number): string {
  if (!text) return ''
  const clean = text.replace(/\s+/g, ' ').trim()
  return clean.length > max ? `${clean.slice(0, max).trimEnd()}…` : clean
}

export function displayTitle(title: string | null | undefined, prompt: string | null | undefined) {
  if (title && title.trim()) return title.trim()
  const fallback = truncate(prompt, 60)
  return fallback || 'Untitled investigation'
}

export function humanize(value: string | null | undefined): string {
  if (!value) return ''
  const s = value.replace(/_/g, ' ').toLowerCase()
  return s.charAt(0).toUpperCase() + s.slice(1)
}

export function safeStringify(value: unknown): string {
  if (value === undefined) return ''
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
