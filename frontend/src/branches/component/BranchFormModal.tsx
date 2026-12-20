import { useEffect, useState, type FormEvent } from 'react'

import type { Branch, BranchInput } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'

type TextField = 'name' | 'location' | 'timezone'

interface FormValues {
  name: string
  location: string
  timezone: string
  is_active: boolean
}

const EMPTY_VALUES: FormValues = {
  name: '',
  location: '',
  timezone: 'UTC',
  is_active: true,
}

function valuesFrom(branch: Branch | null): FormValues {
  if (!branch) return { ...EMPTY_VALUES }
  return {
    name: branch.name,
    location: branch.location,
    timezone: branch.timezone,
    is_active: branch.is_active,
  }
}

function validate(values: FormValues): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!values.name.trim()) errors.name = 'Branch name is required.'
  if (!values.location.trim()) errors.location = 'Location is required.'
  return errors
}

interface BranchFormModalProps {
  open: boolean
  branch: Branch | null
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSubmit: (input: BranchInput) => void
}

const FIELD_CLASS = `${styles.form.input} w-full`

function FieldError({ message, id }: { message?: string; id: string }) {
  if (!message) return null
  return (
    <p className="m-0 text-xs text-[var(--danger)]" id={id}>
      {message}
    </p>
  )
}

export function BranchFormModal({
  open,
  branch,
  isSaving,
  error,
  onClose,
  onSubmit,
}: BranchFormModalProps) {
  const [values, setValues] = useState<FormValues>(EMPTY_VALUES)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!open) return
    setValues(valuesFrom(branch))
    setFieldErrors({})
  }, [open, branch])

  if (!open) return null

  const setText = (field: TextField, value: string) => {
    setValues((current) => ({ ...current, [field]: value }))
    setFieldErrors((current) => {
      if (!current[field]) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return

    const nextErrors = validate(values)
    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const input: BranchInput = {
      name: values.name.trim(),
      location: values.location.trim(),
      timezone: values.timezone.trim() || 'UTC',
      is_active: values.is_active,
    }

    onSubmit(input)
  }

  const isEditing = branch !== null

  return (
    <ModelBase
      open={open}
      title={isEditing ? 'Edit Branch' : 'Add Branch'}
      description={
        isEditing
          ? 'Update the location details or disable the branch.'
          : 'Register a business location that will sell plans and vouchers.'
      }
      titleId="branch-form-title"
      onClose={onClose}
      isBusy={isSaving}
      notice={
        error ? (
          <p role="alert" className={styles.form.notice}>
            {error}
          </p>
        ) : null
      }
    >
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit} noValidate>
          <div className="grid gap-1.5 sm:col-span-2">
            <label className={styles.form.label} htmlFor="branch-name">
              Branch name
            </label>
            <input
              id="branch-name"
              className={FIELD_CLASS}
              value={values.name}
              autoFocus
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.name)}
              aria-describedby={fieldErrors.name ? 'branch-name-error' : undefined}
              onChange={(event) => setText('name', event.target.value)}
            />
            <FieldError message={fieldErrors.name} id="branch-name-error" />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-location">
              Location
            </label>
            <input
              id="branch-location"
              className={FIELD_CLASS}
              value={values.location}
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.location)}
              aria-describedby={fieldErrors.location ? 'branch-location-error' : undefined}
              onChange={(event) => setText('location', event.target.value)}
            />
            <FieldError message={fieldErrors.location} id="branch-location-error" />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-timezone">
              Timezone
            </label>
            <input
              id="branch-timezone"
              className={FIELD_CLASS}
              value={values.timezone}
              list="branch-timezones"
              disabled={isSaving}
              onChange={(event) => setText('timezone', event.target.value)}
            />
            <datalist id="branch-timezones">
              <option value="UTC" />
              <option value="Africa/Accra" />
              <option value="Europe/London" />
              <option value="America/New_York" />
            </datalist>
          </div>

          <label className="flex items-start gap-3 rounded-lg border border-[var(--text)] px-3.5 py-3 sm:col-span-2">
            <input
              type="checkbox"
              checked={values.is_active}
              disabled={isSaving}
              className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  is_active: event.target.checked,
                }))
              }
            />
            <span>
              <span className="block text-sm font-semibold text-[var(--main-dark)]">
                Branch is active
              </span>
              <span className="block text-xs text-[var(--muted)]">
                Inactive branches cannot sell new plans or generate vouchers.
              </span>
            </span>
          </label>

          <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={onClose}
              disabled={isSaving}
              className={`${styles.button.secondary} !text-gray-500` }
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className={styles.button.primarySmall}
            >
              {isSaving
                ? 'Saving…'
                : isEditing
                  ? 'Save changes'
                  : 'Create branch'}
            </button>
          </div>
        </form>
    </ModelBase>
  )
}
