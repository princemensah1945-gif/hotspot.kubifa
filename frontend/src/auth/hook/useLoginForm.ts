/**
 * Form state machine for the login form: client validation, submit lifecycle,
 * and the rate-limit lockout countdown (`429` + `Retry-After`).
 */

import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { useAuth } from '@/auth/hook/useAuth'
import { ApiError } from '@/core/api/client'
import { validateIdentifier, validatePassword } from '@/core/utils/validation'

export interface LoginFieldErrors {
  identifier?: string
  password?: string
}

export interface LoginFormState {
  identifier: string
  password: string
  fieldErrors: LoginFieldErrors
  formError: string | null
  isSubmitting: boolean
  /** Seconds left before the login endpoint accepts another attempt. */
  retryAfter: number
  setIdentifier: (value: string) => void
  setPassword: (value: string) => void
  submit: (event: FormEvent<HTMLFormElement>) => void
}

export function useLoginForm(): LoginFormState {
  const { signIn } = useAuth()

  const [identifier, setIdentifierValue] = useState('')
  const [password, setPasswordValue] = useState('')
  const [fieldErrors, setFieldErrors] = useState<LoginFieldErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [retryAfter, setRetryAfter] = useState(0)

  // Tick the lockout down to zero so the button re-enables on its own.
  useEffect(() => {
    if (retryAfter <= 0) return

    const timer = window.setTimeout(() => {
      setRetryAfter((seconds) => Math.max(0, seconds - 1))
    }, 1000)

    return () => window.clearTimeout(timer)
  }, [retryAfter])

  const setIdentifier = useCallback((value: string) => {
    setIdentifierValue(value)
    setFieldErrors((errors) => ({ ...errors, identifier: undefined }))
  }, [])

  const setPassword = useCallback((value: string) => {
    setPasswordValue(value)
    setFieldErrors((errors) => ({ ...errors, password: undefined }))
  }, [])

  const submit = useCallback(
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault()
      if (isSubmitting || retryAfter > 0) return

      const nextErrors: LoginFieldErrors = {
        identifier: validateIdentifier(identifier),
        password: validatePassword(password),
      }
      setFieldErrors(nextErrors)
      if (nextErrors.identifier || nextErrors.password) return

      setIsSubmitting(true)
      setFormError(null)

      void signIn(identifier.trim(), password)
        .catch((error: unknown) => {
          if (!(error instanceof ApiError)) {
            setFormError('Unexpected error. Please try again.')
            return
          }

          if (error.status === 429) {
            const seconds = error.retryAfter ?? 60
            setRetryAfter(seconds)
            setFormError(`Too many attempts. Try again in ${seconds}s.`)
            return
          }

          if (error.status === 401 || error.status === 403) {
            setFormError('Invalid credentials. Check your email/phone and password.')
            return
          }

          setFormError(error.message)
        })
        .finally(() => setIsSubmitting(false))
    },
    [identifier, password, isSubmitting, retryAfter, signIn],
  )

  return {
    identifier,
    password,
    fieldErrors,
    formError,
    isSubmitting,
    retryAfter,
    setIdentifier,
    setPassword,
    submit,
  }
}
