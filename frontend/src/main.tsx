import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import { App } from '@/App'
import { AuthProvider } from '@/auth/hook/useAuth'
import { BRAND_NAME } from '@/core/branding'

import '@/core/global_theme/index.css'

document.title = BRAND_NAME

const container = document.getElementById('root')

if (!container) {
  throw new Error('Root container #root is missing from index.html.')
}

createRoot(container).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
