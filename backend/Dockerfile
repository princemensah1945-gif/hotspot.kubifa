# =============================================================================
# hotspot.kubifa backend image
#
# Multi-stage:
#   builder     -> resolves dependencies into /opt/venv (never shipped as root)
#   runtime     -> small, non-root runtime (uid/gid 10001)
#   development -> runtime + dev tooling, hot-reload friendly  (compose target)
#   production  -> runtime + multiple uvicorn workers           (compose target)
#
# Base image is pinned by tag AND digest-style version to keep builds
# reproducible; bump both here and in docker-compose.prod.yml together.
# =============================================================================
ARG PYTHON_IMAGE=python:3.12.7-slim-bookworm

# --------------------------------------------------------------------- build --
FROM ${PYTHON_IMAGE} AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    PYTHONDONTWRITEBYTECODE=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /build
COPY requirements.txt ./

RUN python -m pip install --upgrade pip==24.3.1 setuptools==75.6.0 wheel==0.45.1 \
 && python -m pip install --requirement requirements.txt

# ------------------------------------------------------------------- runtime --
FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app \
    APP_HOME=/app

# curl is only here for manual debugging inside the container.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 hotspotkubifa \
 && useradd --uid 10001 --gid 10001 --create-home --shell /bin/bash hotspotkubifa

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=hotspotkubifa:hotspotkubifa pyproject.toml alembic.ini ./
COPY --chown=hotspotkubifa:hotspotkubifa app ./app
COPY --chown=hotspotkubifa:hotspotkubifa alembic ./alembic

USER hotspotkubifa
EXPOSE 8100

# --------------------------------------------------------------------- dev ---
FROM runtime AS development

ENV ENVIRONMENT=development

# The source tree is bind-mounted over /app by docker-compose.yml; this CMD is
# only the fallback when the image runs standalone.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", \
     "--reload", "--proxy-headers"]

# -------------------------------------------------------------------- prod ---
FROM runtime AS production

ENV ENVIRONMENT=production

# uvicorn's multi-process mode (gunicorn+UvicornWorker is deprecated in
# uvicorn >= 0.30; gunicorn is still installed if you prefer it).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", \
     "--workers", "2", "--proxy-headers", "--no-server-header"]
