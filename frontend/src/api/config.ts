const DEFAULT_PROD_API_BASE_URL = 'https://api-incident-triage-agent.onrender.com'
const envBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()
const rawBase = envBase || (import.meta.env.PROD ? DEFAULT_PROD_API_BASE_URL : '')

export const USE_MOCK =
  !import.meta.env.PROD && String(import.meta.env.VITE_USE_MOCK ?? '').toLowerCase() === 'true'

export const API_ROOT = `${rawBase.replace(/\/+$/, '')}/api`
