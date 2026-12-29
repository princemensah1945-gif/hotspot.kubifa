import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

import { useLoginForm } from '@/auth/hook/useLoginForm'
import { styles } from '@/core/global_theme/styles'

const DARK_INPUT =
  'min-w-0 flex-1 rounded-xl border-0 bg-black/40 px-3 py-4 font-mono text-sm text-white placeholder:text-white/35 focus:border-white/70 focus:outline-none block w-full'

const DARK_BUTTON =
  'inline-flex items-center justify-center rounded-xl px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50'

export function LoginForm() {
  const form = useLoginForm()
  const [showPassword, setShowPassword] = useState(false)
  const isLocked = form.isSubmitting || form.retryAfter > 0

  return (
    <form className="grid gap-4 bg-transparent " onSubmit={form.submit} noValidate >
      <div className="grid gap-1.5">
        <label className={`!text-white/75 ${styles.form.label}`} htmlFor="login-identifier">
          Email or phone
        </label>
        <input
          id="login-identifier"
          name="identifier"
          type="text"
          autoComplete="username"
          autoFocus
          className={DARK_INPUT}
          value={form.identifier}
          onChange={(event) => form.setIdentifier(event.target.value)}
          aria-invalid={Boolean(form.fieldErrors.identifier)}
          aria-describedby={form.fieldErrors.identifier ? 'login-identifier-error' : undefined}
          disabled={form.isSubmitting}
        />
        {form.fieldErrors.identifier ? (
          <p className="m-0 text-xs text-[var(--danger)]" id="login-identifier-error">
            {form.fieldErrors.identifier}
          </p>
        ) : null}
      </div>

      <div className="grid gap-1.5">
        <label className={`!text-white/75 ${styles.form.label}`} htmlFor="login-password">
          Password
        </label>
        <div className="relative">
          <input
            id="login-password"
            name="password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            className={`${DARK_INPUT} pr-11`}
            value={form.password}
            onChange={(event) => form.setPassword(event.target.value)}
            aria-invalid={Boolean(form.fieldErrors.password)}
            aria-describedby={form.fieldErrors.password ? 'login-password-error' : undefined}
            disabled={form.isSubmitting}
          />
          <button
            type="button"
            onClick={() => setShowPassword((visible) => !visible)}
            disabled={form.isSubmitting}
            aria-label={showPassword ? 'Hide password' : 'Show password'}
            aria-pressed={showPassword}
            title={showPassword ? 'Hide password' : 'Show password'}
            className="absolute inset-y-0 right-0 grid w-11 place-items-center text-white/60 transition hover:text-white disabled:cursor-not-allowed disabled:opacity-70"
          >
            {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          </button>
        </div>
        {form.fieldErrors.password ? (
          <p className="m-0 text-xs text-[var(--danger)]" id="login-password-error">
            {form.fieldErrors.password}
          </p>
        ) : null}
      </div>

      {form.formError ? (
        <p
          className="m-0 rounded-lg border border-[color-mix(in_srgb,var(--danger)_45%,transparent)] bg-[color-mix(in_srgb,var(--danger)_10%,transparent)] px-3 py-2.5 text-sm text-[var(--danger)]"
          role="alert"
        >
          {form.formError}
        </p>
      ) : null}

      <button
        type="submit"
        className={`mt-1 w-full ${DARK_BUTTON} ${styles.bg.glass}`}
        disabled={isLocked}
      >
        {form.isSubmitting
          ? 'Signing in…'
          : form.retryAfter > 0
            ? `Wait ${form.retryAfter}s`
            : 'Sign in'}
      </button>
    </form>
  )
}
