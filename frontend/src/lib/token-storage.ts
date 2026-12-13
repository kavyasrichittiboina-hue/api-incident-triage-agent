import { USE_MOCK } from '@/api/config'
import type { StoredInvestigation } from '@/types'

const STORAGE_KEY = 'investigations'
const NOTICE_KEY = 'investigations_notice_dismissed'
const CHANGE_EVENT = 'investigations:changed'

export function isMockToken(token: string): boolean {
  return token.startsWith('mock_')
}

function isStoredInvestigation(value: unknown): value is StoredInvestigation {
  if (!value || typeof value !== 'object') return false
  const v = value as Record<string, unknown>
  return (
    typeof v.id === 'string' &&
    typeof v.access_token === 'string' &&
    typeof v.created_at === 'string' &&
    typeof v.title === 'string'
  )
}

function readStoredInvestigations(): StoredInvestigation[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter(isStoredInvestigation)
  } catch {
    return []
  }
}

export function listStoredInvestigations(): StoredInvestigation[] {
  return readStoredInvestigations()
    .filter((item) => USE_MOCK || !isMockToken(item.access_token))
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
}

function writeAll(items: StoredInvestigation[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
  window.dispatchEvent(new Event(CHANGE_EVENT))
}

export function saveStoredInvestigation(item: StoredInvestigation) {
  if (!USE_MOCK && isMockToken(item.access_token)) return
  const others = readStoredInvestigations().filter((i) => i.id !== item.id)
  writeAll([item, ...others])
}

export function removeStoredInvestigation(id: string) {
  writeAll(readStoredInvestigations().filter((i) => i.id !== id))
}

export function getAccessToken(id: string): string | null {
  return listStoredInvestigations().find((i) => i.id === id)?.access_token ?? null
}

export function getStoredInvestigation(id: string): StoredInvestigation | null {
  return listStoredInvestigations().find((i) => i.id === id) ?? null
}

export function subscribeToStorage(callback: () => void) {
  const onStorage = (e: StorageEvent) => {
    if (e.key === STORAGE_KEY) callback()
  }
  window.addEventListener(CHANGE_EVENT, callback)
  window.addEventListener('storage', onStorage)
  return () => {
    window.removeEventListener(CHANGE_EVENT, callback)
    window.removeEventListener('storage', onStorage)
  }
}

export function isNoticeDismissed() {
  return localStorage.getItem(NOTICE_KEY) === '1'
}

export function dismissNotice() {
  localStorage.setItem(NOTICE_KEY, '1')
}
