import { useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { Loader2, Play } from 'lucide-react'
import { createInvestigation } from '@/api/client'
import { toUserMessage } from '@/api/errors'
import { saveStoredInvestigation } from '@/lib/token-storage'
import { truncate } from '@/lib/format'
import { PROMPT_MAX, validateInvestigationInput, type FormErrors } from '@/lib/validation'
import { Button } from '@/components/ui/button'
import { Card, Input, Textarea } from '@/components/ui/primitives'
import { cn } from '@/lib/utils'
import type { CreateInvestigationInput } from '@/types'

const EMPTY: CreateInvestigationInput = { prompt: '', target_base_url: '', openapi_url: '', github_repo: '' }

function Field({
  id,
  label,
  hint,
  error,
  optional,
  aside,
  children,
}: {
  id: string
  label: string
  hint?: string
  error?: string
  optional?: boolean
  aside?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-foreground">
          {label} {optional && <span className="font-normal text-muted-foreground">(optional)</span>}
        </label>
        {aside}
      </div>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-xs text-danger">
          {error}
        </p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      ) : null}
    </div>
  )
}

export function NewInvestigationForm() {
  const navigate = useNavigate()
  const ids = { prompt: useId(), base: useId(), spec: useId(), repo: useId() }
  const [values, setValues] = useState(EMPTY)
  const [errors, setErrors] = useState<FormErrors>({})
  const [touched, setTouched] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const set = (key: keyof CreateInvestigationInput) => (value: string) => {
    const next = { ...values, [key]: value }
    setValues(next)
    if (touched) setErrors(validateInvestigationInput(next))
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setTouched(true)
    const found = validateInvestigationInput(values)
    setErrors(found)
    if (Object.keys(found).length > 0) {
      const first = (['prompt', 'target_base_url', 'openapi_url', 'github_repo'] as const).find((k) => found[k])
      const idMap = { prompt: ids.prompt, target_base_url: ids.base, openapi_url: ids.spec, github_repo: ids.repo }
      if (first) document.getElementById(idMap[first])?.focus()
      return
    }
    setSubmitting(true)
    try {
      const res = await createInvestigation(values)
      saveStoredInvestigation({
        id: res.id,
        title: truncate(values.prompt.trim(), 60),
        created_at: new Date().toISOString(),
        access_token: res.access_token,
      })
      toast.success('Investigation started.')
      navigate(`/investigations/${encodeURIComponent(res.id)}`)
    } catch (error) {
      toast.error(toUserMessage(error))
      setSubmitting(false)
    }
  }

  const count = values.prompt.length
  const describe = (id: string, err?: string) => (err ? `${id}-error` : `${id}-hint`)

  return (
    <Card className="p-4 md:p-5">
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4" aria-label="New investigation">
        <Field
          id={ids.prompt}
          label="What's going wrong?"
          error={errors.prompt}
          hint="Describe the symptom in plain English. The agent plans its own probes."
          aside={
            <span className={cn('font-mono text-xs', count > PROMPT_MAX ? 'text-danger' : 'text-muted-foreground')} aria-live="polite">
              {count}/{PROMPT_MAX}
            </span>
          }
        >
          <Textarea
            id={ids.prompt}
            rows={4}
            required
            value={values.prompt}
            disabled={submitting}
            onChange={(e) => set('prompt')(e.target.value)}
            placeholder="Investigate why my login API returns HTTP 500 with valid credentials"
            aria-invalid={Boolean(errors.prompt)}
            aria-describedby={describe(ids.prompt, errors.prompt)}
          />
        </Field>

        <div className="grid gap-4 md:grid-cols-3">
          <Field id={ids.base} label="Target base URL" error={errors.target_base_url} hint="http(s) only, e.g. https://api.example.com">
            <Input
              id={ids.base}
              type="url"
              inputMode="url"
              required
              autoComplete="off"
              spellCheck={false}
              value={values.target_base_url}
              disabled={submitting}
              onChange={(e) => set('target_base_url')(e.target.value)}
              placeholder="https://api.example.com"
              aria-invalid={Boolean(errors.target_base_url)}
              aria-describedby={describe(ids.base, errors.target_base_url)}
              className="font-mono text-xs"
            />
          </Field>
          <Field id={ids.spec} label="OpenAPI URL" optional error={errors.openapi_url} hint="Enables the contract check">
            <Input
              id={ids.spec}
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              value={values.openapi_url}
              disabled={submitting}
              onChange={(e) => set('openapi_url')(e.target.value)}
              placeholder="https://api.example.com/openapi.json"
              aria-invalid={Boolean(errors.openapi_url)}
              aria-describedby={describe(ids.spec, errors.openapi_url)}
              className="font-mono text-xs"
            />
          </Field>
          <Field id={ids.repo} label="GitHub repository" optional error={errors.github_repo} hint="owner/name. Needed to file an issue.">
            <Input
              id={ids.repo}
              autoComplete="off"
              spellCheck={false}
              value={values.github_repo}
              disabled={submitting}
              onChange={(e) => set('github_repo')(e.target.value)}
              placeholder="acme/api"
              aria-invalid={Boolean(errors.github_repo)}
              aria-describedby={describe(ids.repo, errors.github_repo)}
              className="font-mono text-xs"
            />
          </Field>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
          <p className="text-xs text-muted-foreground text-pretty">
            Nothing is filed on GitHub without your explicit approval.
          </p>
          <Button type="submit" size="lg" disabled={submitting}>
            {submitting ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
            {submitting ? 'Starting…' : 'Start investigation'}
          </Button>
        </div>
      </form>
    </Card>
  )
}
