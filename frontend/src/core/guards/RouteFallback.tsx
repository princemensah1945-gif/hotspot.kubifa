/** Rendered while the session is being resolved from the cookie. */
import { styles } from '@/core/global_theme/styles'

export function RouteFallback({ label = 'Checking session…' }: { label?: string }) {
  return (
    <p className={`m-0 grid min-h-screen place-items-center ${styles.form.importMessage}`} role="status">
      {label}
    </p>
  )
}
