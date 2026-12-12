export class ApiError extends Error {
  readonly status: number
  readonly detail: string | null

  constructor(status: number, detail: string | null) {
    super(friendlyMessage(status, detail))
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }

  get isNotFound() {
    return this.status === 401 || this.status === 404
  }

  get isConflict() {
    return this.status === 409
  }
}

const TOKEN_LIKE = /\b(?:bearer\s+)?[A-Za-z0-9_\-.]{32,}\b/gi

function scrub(text: string): string {
  return text.replace(TOKEN_LIKE, '[hidden]').slice(0, 300)
}

export function friendlyMessage(status: number, detail: string | null): string {
  switch (status) {
    case 0:
      return 'Could not reach the triage service. Check your connection or the backend URL.'
    case 401:
    case 404:
      return 'This investigation is unavailable. It may have been removed, or this browser no longer has access.'
    case 409:
      return detail ? `That action conflicts with the current state: ${scrub(detail)}` : 'That action conflicts with the current state of the investigation.'
    case 422:
      return detail ? `Some details were not accepted: ${scrub(detail)}` : 'Some details were not accepted. Check the form and try again.'
    case 429:
      return 'Too many requests. Wait a moment and try again.'
    default:
      if (status >= 500) return 'The triage service had a problem. Try again in a moment.'
      return 'Something went wrong with that request.'
  }
}

export async function readErrorDetail(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail)) {
        const first = detail[0] as { msg?: unknown } | undefined
        if (first && typeof first.msg === 'string') return first.msg
      }
    }
  } catch {
    // Non-JSON error bodies are intentionally ignored.
  }
  return null
}

export function toUserMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return friendlyMessage(0, null)
}
