import { useEffect, useRef, useState } from 'react'
import { Pause, Play, Radio, WifiOff } from 'lucide-react'
import { Card, SectionHeading } from '@/components/ui/primitives'
import { Button } from '@/components/ui/button'
import { formatAbsolute, formatClock } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { StreamState } from '@/hooks/use-investigation'
import type { StreamEvent, StreamEventType } from '@/types'

const typeStyle: Record<StreamEventType, string> = {
  status_changed: 'text-primary',
  step_started: 'text-muted-foreground',
  step_finished: 'text-foreground',
  tool_call: 'text-muted-foreground',
  evidence_added: 'text-verified',
  report_ready: 'text-verified',
  error: 'text-danger',
}

function StreamIndicator({ state }: { state: StreamState }) {
  const map: Record<StreamState, { label: string; cls: string; icon: React.ReactNode }> = {
    connecting: { label: 'Connecting', cls: 'text-muted-foreground', icon: <Radio className="size-3.5" aria-hidden /> },
    live: {
      label: 'Live',
      cls: 'text-verified',
      icon: <span className="size-2 animate-pulse rounded-full bg-verified" aria-hidden />,
    },
    reconnecting: { label: 'Reconnecting, polling every 3 s', cls: 'text-hypothesis', icon: <WifiOff className="size-3.5" aria-hidden /> },
    closed: { label: 'Stream closed', cls: 'text-muted-foreground', icon: <span className="size-2 rounded-full bg-muted-foreground/50" aria-hidden /> },
    unavailable: { label: 'Stream unavailable', cls: 'text-danger', icon: <WifiOff className="size-3.5" aria-hidden /> },
  }
  const m = map[state]
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-medium', m.cls)} role="status">
      {m.icon}
      {m.label}
    </span>
  )
}

export function LiveTimeline({ events, streamState }: { events: StreamEvent[]; streamState: StreamState }) {
  const scroller = useRef<HTMLDivElement>(null)
  const [pauseOnHover, setPauseOnHover] = useState(true)
  const [hovering, setHovering] = useState(false)
  const paused = pauseOnHover && hovering

  useEffect(() => {
    const el = scroller.current
    if (el && !paused) el.scrollTop = el.scrollHeight
  }, [events, paused])

  return (
    <section aria-labelledby="timeline-heading" className="flex flex-col gap-3">
      <SectionHeading
        id="timeline-heading"
        title="Live timeline"
        description="Events streamed from the agent as they happen."
        aside={
          <div className="flex items-center gap-3">
            <StreamIndicator state={streamState} />
            <Button
              variant="outline"
              size="sm"
              aria-pressed={pauseOnHover}
              onClick={() => setPauseOnHover((p) => !p)}
              title="When on, auto-scroll pauses while your pointer is over the timeline"
            >
              {pauseOnHover ? <Pause aria-hidden /> : <Play aria-hidden />}
              Pause on hover: {pauseOnHover ? 'on' : 'off'}
            </Button>
          </div>
        }
      />
      <Card className="relative">
        {paused && (
          <span className="absolute top-2 right-3 z-10 rounded-sm bg-foreground px-1.5 py-0.5 text-[11px] font-medium text-card">
            Auto-scroll paused
          </span>
        )}
        <div
          ref={scroller}
          onMouseEnter={() => setHovering(true)}
          onMouseLeave={() => setHovering(false)}
          className="scrollbar-thin h-64 overflow-y-auto"
          role="log"
          aria-live="polite"
          aria-label="Investigation events"
          tabIndex={0}
        >
          {events.length === 0 ? (
            <p className="px-3 py-8 text-center text-sm text-muted-foreground">
              {streamState === 'closed' ? 'No live events for a finished investigation.' : 'Waiting for events…'}
            </p>
          ) : (
            <ol className="flex flex-col py-1 font-mono text-xs">
              {events.map((e, i) => (
                <li key={`${e.timestamp}-${i}`} className="grid grid-cols-[4.5rem_7.5rem_1fr] gap-2 px-3 py-1 hover:bg-muted/50">
                  <time dateTime={e.timestamp} title={formatAbsolute(e.timestamp)} className="text-muted-foreground">
                    {formatClock(e.timestamp)}
                  </time>
                  <span className={cn('truncate font-medium', typeStyle[e.type])}>{e.type}</span>
                  <span className="break-words text-foreground">{e.message}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </Card>
    </section>
  )
}
