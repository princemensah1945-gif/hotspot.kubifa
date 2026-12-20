import { LoginForm } from '@/auth/component/LoginForm'
import { AuthLayout } from '@/core/layout/auth_layout/AuthLayout'

export function LoginPage() {
  return (
    <AuthLayout
      title="Jojo's Community Network"
      subtitle="Sign in to the hotspot"
    >
      <LoginForm />
    </AuthLayout>
  )
}
