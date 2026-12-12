const rawBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

export const USE_MOCK = String(import.meta.env.VITE_USE_MOCK ?? '').toLowerCase() === 'true'

export const API_ROOT = `${rawBase.replace(/\/+$/, '')}/api`
