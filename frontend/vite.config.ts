import { fileURLToPath, URL } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// ---------------------------------------------------------------------------
// Vite config for the React + TypeScript admin client.
//
// The `@/` alias points at `src/` so feature code imports stay stable no
// matter how deep a file sits (see tsconfig "paths").
// ---------------------------------------------------------------------------

const DEV_PORT = 5173
// Inside Docker the backend is reachable as http://backend:8000.
const API_PROXY_TARGET = process.env.FRONTEND_API_PROXY_TARGET || 'http://backend:8000'

// Hosts the dev server accepts (Vite's Host-header / DNS-rebinding guard,
// enforced since 5.4.12). The Cloudflare Tunnel publishes this dev server
// under its own hostname, which Vite otherwise rejects with "Blocked request".
// Override per deployment:
//   FRONTEND_ALLOWED_HOSTS="portal.example.com,.example.com"
const ALLOWED_HOSTS = (
  process.env.FRONTEND_ALLOWED_HOSTS ||
  ''
)
  .split(',')
  .map((host) => host.trim())
  .filter(Boolean)

export default defineConfig({
  plugins: [react()],

  // Environment variables with these prefixes are exposed to the browser.
  // FRONTEND_API_BASE_URL is the one the app reads (see src/core/api/config.ts).
  envPrefix: ['VITE_', 'FRONTEND_'],

  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },

  server: {
    host: '0.0.0.0', // required so the dev server is reachable from the host
    port: DEV_PORT,
    strictPort: true,
    // The Cloudflare Tunnel publishes this dev server under its hostname;
    // Vite rejects unknown Host headers unless they are listed here.
    allowedHosts: ALLOWED_HOSTS,
    // Bind-mounted source on Linux/macOS/Windows: polling makes HMR reliable.
    watch: { usePolling: true, interval: 300 },
    proxy: {
      // The backend serves everything under /api/v1 - keep the prefix intact.
      '/api': {
        target: API_PROXY_TARGET,
        changeOrigin: true,
      },
    },
  },

  preview: {
    host: '0.0.0.0',
    port: 4173,
  },

  build: {
    outDir: 'dist',
    sourcemap: false,
    target: 'es2022',
    // Inline the full-quality tower background (~470 KB) instead of emitting
    // a separate image request, so captive-portal pages paint immediately.
    assetsInlineLimit: 600 * 1024,
  },
})
