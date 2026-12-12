import { useCallback, useEffect, useRef, useState } from 'react'
import useSWR from 'swr'
import { getInvestigation, subscribeToEvents } from '@/api/client'
import { ApiError } from '@/api/errors'
import { isTerminal } from '@/lib/status'
import type { Investigation, InvestigationStatus, StreamEvent } from '@/types'

export const investigationKey = (id: string) => ['investigation', id] as const

const REFETCH_TYPES = new Set<StreamEvent['type']>(['status_changed', 'step_finished', 'evidence_added', 'report_ready'])
const POLL_MS = 3000
const REFETCH_THROTTLE_MS = 500
const MAX_EVENTS = 300

export function useInvestigationData(id: string, opts: { poll?: boolean } = {}) {
  return useSWR<Investigation, ApiError>(investigationKey(id), () => getInvestigation(id), {
    refreshInterval: (data) => (opts.poll && !isTerminal(data?.status) ? POLL_MS : 0),
    shouldRetryOnError: (err) => !(err instanceof ApiError && err.isNotFound),
    revalidateOnFocus: false,
    keepPreviousData: true,
  })
}

export type StreamState = 'connecting' | 'live' | 'reconnecting' | 'closed' | 'unavailable'

/**
 * Follows an investigation: SSE stream for live events, throttled refetch on
 * meaningful events, and 3 s polling while the stream is down. Stops on terminal status.
 */
export function useInvestigation(id: string) {
  const [streamState, setStreamState] = useState<StreamState>('connecting')
  const [events, setEvents] = useState<StreamEvent[]>([])
  const polling = streamState === 'reconnecting' || streamState === 'connecting'
  const swr = useInvestigationData(id, { poll: polling })
  const { mutate } = swr
  const status: InvestigationStatus | undefined = swr.data?.status
  const terminal = isTerminal(status)

  const lastRefetch = useRef(0)
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null)

  const scheduleRefetch = useCallback(() => {
    if (pending.current) return
    const wait = Math.max(0, lastRefetch.current + REFETCH_THROTTLE_MS - Date.now())
    pending.current = setTimeout(() => {
      pending.current = null
      lastRefetch.current = Date.now()
      void mutate()
    }, wait)
  }, [mutate])

  useEffect(
    () => () => {
      if (pending.current) clearTimeout(pending.current)
    },
    [],
  )

  const notFound = swr.error instanceof ApiError && swr.error.isNotFound

  useEffect(() => {
    setEvents([])
  }, [id])

  useEffect(() => {
    if (terminal || notFound) {
      setStreamState('closed')
      return
    }
    setStreamState('connecting')
    const sub = subscribeToEvents(id, {
      onConnected: () => setStreamState('live'),
      onDisconnected: () => setStreamState('reconnecting'),
      onFatal: () => setStreamState('unavailable'),
      onEvent: (event) => {
        setEvents((prev) => {
          const next = [...prev, event]
          return next.length > MAX_EVENTS ? next.slice(next.length - MAX_EVENTS) : next
        })
        if (REFETCH_TYPES.has(event.type)) scheduleRefetch()
      },
    })
    return () => sub.close()
  }, [id, terminal, notFound, scheduleRefetch])

  return { ...swr, events, streamState }
}
