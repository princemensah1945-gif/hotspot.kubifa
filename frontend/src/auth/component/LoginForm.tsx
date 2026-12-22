import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

import { useLoginForm } from '@/auth/hook/useLoginForm'
import { styles } from '@/core/global_theme/styles'

export function LoginForm() {
  const form = useLoginForm()
  const [showPassword, setShowPassword] = useState(false)
  const isLocked = form.isSubmitting || form.retryAfter > 0

  return (
    <form className="grid gap-4 bg-transparent " onSubmit={form.submit} noValidate >
      <div className="grid gap-1.5">
        <label className={styles.form.label} htmlFor="login-identifier">
          Email or phone
        </label>
        <input
          id="login-identifier"
          name="identifier"
          type="text"
          autoComplete="username"
          autoFocus
          className={`${styles.form.input} block w-full !bg-transparent backdrop-blur-md`}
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
        <label className={styles.form.label} htmlFor="login-password">
          Password
        </label>
        <div className="relative">
          <input
            id="login-password"
            name="password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            className={`${styles.form.input} block w-full pr-11 !bg-transparent backdrop-blur-md`}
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
            className="absolute inset-y-0 right-0 grid w-11 place-items-center text-[var(--muted)] transition hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-70"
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
        className={`mt-1 w-full ${styles.button.primary}`}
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
