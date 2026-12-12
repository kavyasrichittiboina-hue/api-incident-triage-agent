import { API_ROOT, USE_MOCK } from './config'
import { ApiError, readErrorDetail } from './errors'
import { openAuthorizedStream, type StreamHandlers, type StreamSubscription } from './sse'
import * as mock from './mock'
import { getAccessToken } from '@/lib/token-storage'
import type {
  ApprovalInput,
  ApprovalResponse,
  CreateInvestigationInput,
  CreateInvestigationResponse,
  Investigation,
} from '@/types'

function requireToken(id: string): string {
  const token = getAccessToken(id)
  if (!token) throw new ApiError(401, null)
  return token
}

async function request<T>(path: string, init: RequestInit & { token?: string } = {}): Promise<T> {
  const { token, headers, ...rest } = init
  let response: Response
  try {
    response = await fetch(`${API_ROOT}${path}`, {
      ...rest,
      headers: {
        Accept: 'application/json',
        ...(rest.body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    })
  } catch {
    throw new ApiError(0, null)
  }
  if (!response.ok) throw new ApiError(response.status, await readErrorDetail(response))
  return (await response.json()) as T
}

function encodeId(id: string) {
  return encodeURIComponent(id)
}

export async function createInvestigation(input: CreateInvestigationInput): Promise<CreateInvestigationResponse> {
  const body: CreateInvestigationInput = {
    prompt: input.prompt.trim(),
    target_base_url: input.target_base_url.trim(),
    ...(input.openapi_url?.trim() ? { openapi_url: input.openapi_url.trim() } : {}),
    ...(input.github_repo?.trim() ? { github_repo: input.github_repo.trim() } : {}),
  }
  if (USE_MOCK) return mock.mockCreateInvestigation(body)
  return request('/investigations', { method: 'POST', body: JSON.stringify(body) })
}

export async function getInvestigation(id: string): Promise<Investigation> {
  const token = requireToken(id)
  if (USE_MOCK) return mock.mockGetInvestigation(id, token)
  return request(`/investigations/${encodeId(id)}`, { token })
}

export async function submitApproval(id: string, input: ApprovalInput): Promise<ApprovalResponse> {
  const token = requireToken(id)
  if (USE_MOCK) return mock.mockSubmitApproval(id, token, input)
  return request(`/investigations/${encodeId(id)}/approval`, {
    method: 'POST',
    token,
    body: JSON.stringify(input),
  })
}

export function subscribeToEvents(id: string, handlers: StreamHandlers): StreamSubscription {
  const token = getAccessToken(id)
  if (!token) {
    handlers.onFatal(401)
    return { close() {} }
  }
  if (USE_MOCK) return mock.mockSubscribe(id, token, handlers)
  return openAuthorizedStream(`${API_ROOT}/investigations/${encodeId(id)}/events`, token, handlers)
}
