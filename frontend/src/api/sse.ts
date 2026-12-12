import { fetchEventSource, type EventSourceMessage } from '@microsoft/fetch-event-source'
import type { StreamEvent, StreamEventType } from '@/types'

export interface StreamHandlers {
  onEvent: (event: StreamEvent) => void
  onConnected: () => void
  onDisconnected: () => void
  onFatal: (status: number) => void
}

export interface StreamSubscription {
  close: () => void
}

const EVENT_TYPES: StreamEventType[] = [
  'status_changed',
  'step_started',
  'step_finished',
  'tool_call',
  'evidence_added',
  'report_ready',
  'error',
]

class FatalStreamError extends Error {
  constructor(readonly status: number) {
    super('fatal stream error')
  }
}

class RetriableStreamError extends Error {}

export function parseStreamEvent(raw: string): StreamEvent | null {
  try {
    const data: unknown = JSON.parse(raw)
    if (!data || typeof data !== 'object') return null
    const d = data as Record<string, unknown>
    if (typeof d.type !== 'string' || !EVENT_TYPES.includes(d.type as StreamEventType)) return null
    return {
      type: d.type as StreamEventType,
      message: typeof d.message === 'string' ? d.message : '',
      timestamp: typeof d.timestamp === 'string' ? d.timestamp : new Date().toISOString(),
      payload: d.payload && typeof d.payload === 'object' ? (d.payload as Record<string, unknown>) : {},
    }
  } catch {
    return null
  }
}

const BASE_DELAY = 1000
const MAX_DELAY = 30_000

/**
 * SSE over fetch so the Bearer token travels in a header, never the URL.
 * Reconnection is driven here (not by the library) to get exponential backoff.
 */
export function openAuthorizedStream(
  url: string,
  token: string,
  handlers: StreamHandlers,
): StreamSubscription {
  let closed = false
  let attempt = 0
  let controller: AbortController | null = null
  let retryTimer: ReturnType<typeof setTimeout> | null = null

  const scheduleReconnect = () => {
    if (closed) return
    const delay = Math.min(MAX_DELAY, BASE_DELAY * 2 ** attempt) + Math.random() * 250
    attempt += 1
    retryTimer = setTimeout(connect, delay)
  }

  const connect = () => {
    if (closed) return
    controller = new AbortController()
    fetchEventSource(url, {
      signal: controller.signal,
      openWhenHidden: true,
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'text/event-stream',
      },
      async onopen(response) {
        const type = response.headers.get('content-type') ?? ''
        if (response.ok && type.includes('text/event-stream')) {
          attempt = 0
          handlers.onConnected()
          return
        }
        if (response.status === 401 || response.status === 404) {
          throw new FatalStreamError(response.status)
        }
        throw new RetriableStreamError()
      },
      onmessage(message: EventSourceMessage) {
        if (!message.data) return
        const event = parseStreamEvent(message.data)
        if (event) handlers.onEvent(event)
      },
      onclose() {
        throw new RetriableStreamError()
      },
      onerror(error) {
        throw error
      },
    }).catch((error: unknown) => {
      if (closed) return
      if (error instanceof FatalStreamError) {
        closed = true
        handlers.onFatal(error.status)
        return
      }
      handlers.onDisconnected()
      scheduleReconnect()
    })
  }

  connect()

  return {
    close() {
      closed = true
      if (retryTimer) clearTimeout(retryTimer)
      controller?.abort()
    },
  }
}
