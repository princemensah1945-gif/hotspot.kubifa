# =============================================================================
# Kojo's Hotspot frontend image (Vite + React + TypeScript + Tailwind CSS)
#
#   target=development -> Vite dev server with HMR on :5173
#   target=production  -> static bundle served by `serve` on :3000
#
# There is no Nginx layer: on a self-hosted PaaS the platform's own reverse
# proxy terminates TLS and routes the domain to the container port below.
# =============================================================================
ARG NODE_IMAGE=node:20.18.1-alpine3.20

# --------------------------------------------------------------------- deps --
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
# `npm ci` when a lockfile exists, otherwise a reproducible install.
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; \
    else npm install --no-audit --no-fund; fi

# ---------------------------------------------------------------------- dev --
FROM deps AS development
ENV NODE_ENV=development
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]

# -------------------------------------------------------------------- build --
FROM deps AS build
ENV NODE_ENV=production
COPY . .
# Baked into the bundle at build time. Empty means "same origin as the SPA",
# which is what a PaaS that path-routes /api to the backend wants.
ARG FRONTEND_API_BASE_URL=""
ENV FRONTEND_API_BASE_URL=${FRONTEND_API_BASE_URL}
# ALSO build-time. Vite replaces `import.meta.env.FRONTEND_*` with literals
# while running `npm run build`, so these can only come from build args -
# setting them in the container's runtime `environment:` has no effect on a
# prebuilt bundle.
ARG FRONTEND_WHATSAPP_NUMBER=""
ARG FRONTEND_WHATSAPP_COUNTRY_CODE="233"
ENV FRONTEND_WHATSAPP_NUMBER=${FRONTEND_WHATSAPP_NUMBER}
ENV FRONTEND_WHATSAPP_COUNTRY_CODE=${FRONTEND_WHATSAPP_COUNTRY_CODE}
RUN npm run build

# --------------------------------------------------------------------- prod --
# `serve -s` is a static file server with SPA fallback (unknown paths return
# index.html, so client-side routes such as /b/3 survive a hard refresh).
FROM ${NODE_IMAGE} AS production
ENV NODE_ENV=production
RUN npm install --global serve@14.2.4 && npm cache clean --force
WORKDIR /app
COPY --from=build /app/dist ./dist
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:3000/ > /dev/null || exit 1
CMD ["serve", "-s", "dist", "-l", "3000"]
