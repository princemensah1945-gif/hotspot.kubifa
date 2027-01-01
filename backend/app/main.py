"""FastAPI application entrypoint.

Composition root: builds the app, enables credentialed CORS for the Vite dev
server, mounts the admin auth bounded context under `settings.api_v1_prefix`
(env `API_V1_PREFIX`, default `/api/v1`) and translates `AppError` into stable
JSON envelopes. `/health` stays at the root so compose healthchecks and the
reverse proxy keep working unchanged.

Swap point (FastAPI -> Flask): keep `app/core/*` untouched; re-implement the
router in `app/admin/route.py` and reuse `service.py` as-is.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.admin.route import router as admin_auth_router
from app.admin.seed import ensure_admin_seeded
from app.alerts.presentation.http.alert_router import router as alert_router
from app.branches.presentation.http.branch_router import router as branch_router
from app.branches.presentation.http.public_branch_router import (
    router as public_branch_router,
)
from app.branches.domain.services.portal_identity import branch_portal_path
from app.branches.infrastructure.persistence.sqlalchemy.backfill import (
    ensure_branch_portal_identities,
)
from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
    SqlAlchemyBranchRepository,
)
from app.shared.persistence.base import session_scope
from app.core.checks import run_all_checks
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.dashboard.presentation.http.dashboard_router import router as dashboard_router
from app.devices.presentation.http.device_files_router import router as device_files_router
from app.devices.presentation.http.device_router import router as device_router
from app.devices.presentation.http.infrastructure_router import (
    router as infrastructure_router,
)
from app.finance.presentation.http.finance_router import router as finance_router
from app.plans.presentation.http.plan_router import router as plan_router
from app.plans.presentation.http.public_plan_router import router as public_plan_router
from app.radius.infrastructure.seed import ensure_radius_seeded
from app.radius.presentation.http.radius_router import router as radius_router
from app.schedules.presentation.http.schedule_router import router as schedule_router
from app.sessions.presentation.http.public_session_router import (
    router as public_session_router,
)
from app.sessions.presentation.http.session_router import router as session_router
from app.shared.exceptions import AppError
from app.templates.infrastructure.seed import ensure_templates_seeded
from app.templates.presentation.http.template_router import router as template_router
from app.vouchers.presentation.http.public_voucher_router import (
    router as public_voucher_router,
)
from app.vouchers.presentation.http.voucher_router import router as voucher_router
from app.vpn.presentation.http.vpn_router import router as vpn_router

_PROCESS_STARTED_AT = time.time()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the configured admin plus the default templates/RADIUS config."""
    ensure_admin_seeded()
    ensure_branch_portal_identities()
    ensure_templates_seeded()
    ensure_radius_seeded()
    yield
    dispose_engine()


settings = get_settings()

app = FastAPI(
    title="hotspot.kubifa API",
    version=__version__,
    description="hotspot.kubifa admin API (authenticated staff only).",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
    lifespan=lifespan,
)

# The browser must send cookies, so credentials are allowed. Retry-After is
# exposed so the login button can display the exact lockout countdown.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After", "Content-Disposition"],
)

app.include_router(admin_auth_router, prefix=settings.api_v1_prefix)
app.include_router(alert_router, prefix=settings.api_v1_prefix)
app.include_router(schedule_router, prefix=settings.api_v1_prefix)
app.include_router(dashboard_router, prefix=settings.api_v1_prefix)
app.include_router(branch_router, prefix=settings.api_v1_prefix)
app.include_router(public_branch_router, prefix=settings.api_v1_prefix)
app.include_router(plan_router, prefix=settings.api_v1_prefix)
app.include_router(public_plan_router, prefix=settings.api_v1_prefix)
app.include_router(voucher_router, prefix=settings.api_v1_prefix)
app.include_router(public_voucher_router, prefix=settings.api_v1_prefix)
app.include_router(finance_router, prefix=settings.api_v1_prefix)
app.include_router(template_router, prefix=settings.api_v1_prefix)
app.include_router(radius_router, prefix=settings.api_v1_prefix)
# Static `/devices/topology`, `/devices/reserved-ips` and
# `/devices/infrastructure` must be registered before `/devices/{device_id}`.
app.include_router(infrastructure_router, prefix=settings.api_v1_prefix)
app.include_router(device_router, prefix=settings.api_v1_prefix)
app.include_router(device_files_router, prefix=settings.api_v1_prefix)
app.include_router(session_router, prefix=settings.api_v1_prefix)
app.include_router(public_session_router, prefix=settings.api_v1_prefix)
app.include_router(vpn_router, prefix=settings.api_v1_prefix)


@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    """Map every expected domain/application failure onto one JSON shape."""
    return JSONResponse(
        exc.to_payload(),
        status_code=exc.http_status,
        headers=exc.headers or None,
    )


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Never leak SQL syntax, table names or stack traces to clients."""
    logger.error(
        "database_error path=%s method=%s error=%s",
        request.url.path,
        request.method,
        type(exc).__name__,
        exc_info=True,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."},
    )


def _redacted_validation_errors(errors: list[dict]) -> list[dict]:
    """Never echo a submitted switch_secret back in a 422 response."""
    redacted: list[dict] = []
    for error in errors:
        item = dict(error)
        loc = tuple(item.get("loc") or ())
        if "switch_secret" in loc or "switchSecret" in loc:
            item.pop("input", None)
        elif isinstance(item.get("input"), dict):
            cleaned = {
                key: value
                for key, value in item["input"].items()
                if key not in ("switch_secret", "switchSecret")
            }
            if cleaned != item["input"]:
                item["input"] = cleaned
        redacted.append(item)
    return redacted


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": _redacted_validation_errors(list(exc.errors()))},
    )


@app.get("/b/{branch_id}", include_in_schema=False)
@app.get("/b/{branch_id}/{rest:path}", include_in_schema=False)
def legacy_branch_portal_redirect(
    branch_id: int, request: Request, rest: str = ""
):
    """Temporary redirect from sequential `/b/<id>` URLs to the public portal."""
    if not get_settings().portal_legacy_branch_redirect:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    try:
        with session_scope() as session:
            branch = SqlAlchemyBranchRepository(session).get(branch_id)
    except Exception:  # noqa: BLE001 - lookup failure behaves like 404
        branch = None
    if branch is None or not branch.is_active:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    target = branch_portal_path(branch.branch_slug, branch.portal_key)
    if rest:
        target = f"{target}/{rest.lstrip('/')}"
    query = str(request.url.query or "")
    if query:
        target = f"{target}?{query}"
    return RedirectResponse(url=target, status_code=307)


@app.get("/health", tags=["ops"], summary="Liveness + dependency health")
def health() -> JSONResponse:
    """Report DB, Redis and Celery-broker status.

    Returns 200 when every dependency answers, 503 when any of them does not,
    so orchestrators and `docker compose` healthchecks can rely on the status
    code alone.
    """
    checks = run_all_checks()
    healthy = all(check["ok"] for check in checks.values())

    payload = {
        "status": "ok" if healthy else "degraded",
        "service": settings.app_name,
        "version": __version__,
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - _PROCESS_STARTED_AT, 3),
        "checks": checks,
    }
    return JSONResponse(payload, status_code=200 if healthy else 503)
