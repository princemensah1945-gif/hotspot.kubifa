import { LoginForm } from '@/auth/component/LoginForm'
import { BrandName } from '@/core/component/BrandName'
import { AuthLayout } from '@/core/layout/auth_layout/AuthLayout'

export function LoginPage() {
  return (
    <AuthLayout
      title={<BrandName variant="dark" />}
      subtitle="Sign in to the hotspot"
    >
      <LoginForm />
    </AuthLayout>
  )
}
