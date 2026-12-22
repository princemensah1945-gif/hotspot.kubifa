# Frontend (hotspot.kubifa)

React + TypeScript + [Vite](https://vitejs.dev), styled with Tailwind CSS.
The admin auth flow (login, cookie session, route guards) is wired to
`/api/v1/auth/*`.

## Structure

```
src/
├── auth/
│   ├── component/   LoginForm (presentational)
│   ├── hook/        useAuth (session provider), useLoginForm (form state)
│   ├── pages/       LoginPage, DashboardPage
│   └── service/     authService -> /auth/login|refresh|logout|me
└── core/
    ├── api/         fetch client (cookies + 401 refresh), config, types
    ├── guards/      RequireAuth, GuestOnly, RouteFallback
    ├── global_theme/  Tailwind config + global stylesheet
    ├── layout/
    │   └── auth_layout/  AuthLayout
    └── utils/       field validation
```

`@/` is an alias for `src/` (see `tsconfig.json` and `vite.config.ts`).

## Theme

Light theme only. All design tokens live in
`src/core/global_theme/tailwind.config.js`:

| Token | Value | Usage |
| --- | --- | --- |
| `main` | `#f4f6f9` | page background, inset panels |
| `white` | `#ffffff` | cards / inputs |
| `accent` | `#22d3a6` | focus ring, primary button |
| `ink` / `ink-muted` | `#0f172a` / `#64748b` | text |
| `edge` | `#e2e8f0` | borders |
| `danger` | `#dc2626` | errors |

Fonts (Google Fonts, loaded in `index.html`): **Plus Jakarta Sans**
(`font-display`, headings), **Inter** (`font-sans`, body), **Roboto Mono**
(`font-mono`, IDs/codes).

`src/core/global_theme/index.css` is imported once from `src/main.tsx`; it
contains the `@tailwind` layers and the few shared component classes
(`surface-card`, `surface-panel`).

## Session model

* The backend sets HttpOnly `admin_at` / `admin_rt` cookies; JavaScript never
  stores tokens.
* `apiFetch` sends `credentials: 'include'` and retries a 401 once after
  rotating the refresh token (single-flight, since refresh tokens are
  single-use).
* `AuthProvider` bootstraps from `GET /auth/me` and the guards render a
  fallback while the session is being resolved.

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run dev` | Vite dev server on `0.0.0.0:5173` (used by Docker) |
| `npm run build` | Typecheck (`tsc --noEmit`) + production bundle into `dist/` |
| `npm run typecheck` | Typecheck only |
| `npm run preview` | Serve the built bundle locally |

## Environment

| Variable | Meaning |
| --- | --- |
| `FRONTEND_API_BASE_URL` | Base URL the **browser** uses for the API (e.g. `http://localhost:8000`). Leave empty to use the same origin through the Vite proxy (dev) or the PaaS reverse proxy (production). |
| `FRONTEND_API_PROXY_TARGET` | Dev-server proxy target for `/api/*` (default `http://backend:8000`, i.e. the compose service name). |

## Docker note

The dev service bind-mounts the source but keeps `/app/node_modules` in an
anonymous volume. After changing `package.json` you must recreate that volume,
otherwise the container keeps the old dependencies:

```bash
docker compose up -d --force-recreate --renew-anon-volumes frontend
```

## Public portal routes

| Route | Audience | Header |
| --- | --- | --- |
| `/` | owner / admin | **Login** visible |
| `/b/:branchId` | hotspot customer of one branch | **Login hidden** |

`/b/:branchId` lists only that branch's active plans
(`GET /api/v1/public/plans?branch_id=`). The MikroTik hotspot pages reach it
through `{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}`, where each placeholder is named
after its source (`PORTAL_BASE_URL` env var and the device's `branch_id`).

## Production image (self-hosted PaaS)

There is **no Nginx** anywhere in this repo. The `production` Dockerfile target
serves the static bundle with `serve -s` (SPA fallback) on port **3100**; the
PaaS reverse proxy owns TLS and the domain.

* Leave `FRONTEND_API_BASE_URL` **empty** so the browser calls the API on the
  same origin (`/api/v1`), and route `/api` to the backend service in the PaaS.
* Set the backend's `PORTAL_BASE_URL` to the public portal origin - that value
  is what the hotspot templates link back to.

