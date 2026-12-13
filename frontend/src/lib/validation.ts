import type { CreateInvestigationInput } from '@/types'

export const PROMPT_MAX = 2000
export const GITHUB_REPO_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9._-]{1,100}$/

export type FormErrors = Partial<Record<keyof CreateInvestigationInput, string>>

export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value)
    return (url.protocol === 'http:' || url.protocol === 'https:') && Boolean(url.hostname)
  } catch {
    return false
  }
}

export function validateInvestigationInput(input: CreateInvestigationInput): FormErrors {
  const errors: FormErrors = {}
  const prompt = input.prompt.trim()
  if (!prompt) errors.prompt = 'Describe the API problem you want investigated.'
  else if (input.prompt.length > PROMPT_MAX)
    errors.prompt = `Keep the description under ${PROMPT_MAX} characters.`

  const target = input.target_base_url.trim()
  if (!target) errors.target_base_url = 'A target base URL is required.'
  else if (!isHttpUrl(target)) errors.target_base_url = 'Enter a full http:// or https:// URL.'

  const spec = input.openapi_url?.trim()
  if (spec && !isHttpUrl(spec)) errors.openapi_url = 'Enter a full http:// or https:// URL, or leave it blank.'

  const repo = input.github_repo?.trim()
  if (repo && !GITHUB_REPO_PATTERN.test(repo))
    errors.github_repo = 'Use the owner/name format, for example acme/payments-api.'

  return errors
}
