"""Admin voucher routes, mounted at `/api/v1/vouchers`.

    POST /api/v1/vouchers/generate
    GET  /api/v1/vouchers
    POST /api/v1/vouchers/{voucher_id}/void
    GET  /api/v1/vouchers/export        (CSV)
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.admin.models import AdminUser
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.presentation.http.plan_router import get_plan_repository
from app.shared.clock import utcnow
from app.shared.persistence.dependencies import get_db
from app.vouchers.application.commands.generate_batch import (
    GenerateBatchCommand,
    GenerateBatchHandler,
)
from app.vouchers.application.dto import VoucherDTO
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_repo import (
    SqlAlchemyVoucherRepository,
)

router = APIRouter(prefix="/vouchers", tags=["vouchers"])

StatusFilter = Literal["UNUSED", "LOCKED", "USED", "IN_USE", "VOID", "EXPIRED"]


# ------------------------------------------------------------ composition ---
def get_voucher_repository(
    session: Session = Depends(get_db),
) -> VoucherRepository:
    return SqlAlchemyVoucherRepository(session)


def get_generate_batch_handler(
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    plans: PlanRepository = Depends(get_plan_repository),
) -> GenerateBatchHandler:
    return GenerateBatchHandler(plans=plans, vouchers=vouchers)


def _status_filter(value: StatusFilter | None) -> VoucherStatus | None:
    return VoucherStatus(value) if value else None


# ------------------------------------------------------------- contracts ---
class GenerateBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=5000)
    batch_name: str | None = Field(default=None, max_length=128)



class VoucherResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    formatted_code: str
    hidden_username: str
    branch_id: int
    plan_id: int
    batch_id: int | None
    status: str
    mac_address: str | None
    batch_name: str | None
    locked_at: datetime | None
    used_at: datetime | None
    voided_at: datetime | None
    expires_at: datetime | None
    expiry_days: int = 30
    created_at: datetime | None
    switch_secret: str | None = None
    switch_secret_regenerated_at: datetime | None = None
    switch_failed_attempts: int = 0
    switch_locked_until: datetime | None = None


class VoucherSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    unused: int
    locked: int
    used: int
    in_use: int
    void: int
    expired: int


class VoucherListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[VoucherResponse]
    total: int
    page: int
    page_size: int
    summary: VoucherSummaryResponse


class GenerateBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_id: int
    branch_id: int
    plan_id: int
    quantity: int
    name: str | None
    created_by: str | None
    vouchers: list[VoucherResponse]


# --------------------------------------------------------------- routes ---
@router.post(
    "/generate",
    response_model=GenerateBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a batch of vouchers for a plan",
)
def generate_batch(
    payload: GenerateBatchRequest,
    admin: AdminUser = Depends(get_current_admin),
    handler: GenerateBatchHandler = Depends(get_generate_batch_handler),
) -> GenerateBatchResponse:
    result = handler.handle(
        GenerateBatchCommand(
            plan_id=payload.plan_id,
            quantity=payload.quantity,
            batch_name=payload.batch_name,
            created_by=admin.email,
        )
    )
    return GenerateBatchResponse.model_validate(result)


@router.get(
    "",
    response_model=VoucherListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List vouchers with optional filters",
)
def list_vouchers(
    branch_id: int | None = Query(default=None, ge=1),
    plan_id: int | None = Query(default=None, ge=1),
    status_filter: StatusFilter | None = Query(default=None, alias="status"),
    batch_id: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    repository: VoucherRepository = Depends(get_voucher_repository),
) -> VoucherListResponse:
    term = (search or q or "").strip() or None
    list_kwargs = {
        "branch_id": branch_id,
        "plan_id": plan_id,
        "status": _status_filter(status_filter),
        "batch_id": batch_id,
        "offset": (page - 1) * page_size,
        "limit": page_size,
    }
    if term:
        list_kwargs["search"] = term
    items, total = repository.list(**list_kwargs)
    names = repository.batch_names(
        {item.batch_id for item in items if item.batch_id is not None}
    )
    counts = repository.summary()
    return VoucherListResponse(
        items=[
            VoucherResponse.model_validate(
                VoucherDTO.from_entity(
                    voucher, names.get(voucher.batch_id) if voucher.batch_id else None
                )
            )
            for voucher in items
        ],
        total=total,
        page=page,
        page_size=page_size,
        summary=VoucherSummaryResponse(
            total=sum(counts.values()),
            unused=counts["UNUSED"],
            locked=counts["LOCKED"],
            used=counts["USED"],
            in_use=counts["IN_USE"],
            void=counts["VOID"],
            expired=counts["EXPIRED"],
        ),
    )


@router.get(
    "/export",
    dependencies=[Depends(get_current_admin)],
    summary="Export vouchers as CSV",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_vouchers(
    branch_id: int | None = Query(default=None, ge=1),
    plan_id: int | None = Query(default=None, ge=1),
    status_filter: StatusFilter | None = Query(default=None, alias="status"),
    batch_id: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=10_000, ge=1, le=50_000),
    repository: VoucherRepository = Depends(get_voucher_repository),
) -> StreamingResponse:
    term = (search or q or "").strip() or None
    export_kwargs = {
        "branch_id": branch_id,
        "plan_id": plan_id,
        "status": _status_filter(status_filter),
        "batch_id": batch_id,
        "limit": limit,
    }
    if term:
        export_kwargs["search"] = term
    vouchers = repository.list_for_export(**export_kwargs)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "code",
            "branch_id",
            "plan_id",
            "batch_id",
            "status",
            "mac_address",
            "used_at",
            "expires_at",
            "created_at",
            "switch_secret",
        ]
    )
    for voucher in vouchers:
        writer.writerow(
            [
                voucher.code.formatted,
                voucher.branch_id,
                voucher.plan_id,
                voucher.batch_id or "",
                voucher.status.value,
                str(voucher.active_mac) if voucher.active_mac else "",
                voucher.used_at.isoformat() if voucher.used_at else "",
                voucher.expires_at.isoformat() if voucher.expires_at else "",
                voucher.created_at.isoformat() if voucher.created_at else "",
                voucher.switch_secret or "",
            ]
        )

    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vouchers.csv"'},
    )


@router.post(
    "/{voucher_id}/void",
    response_model=VoucherResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Void an unused or locked voucher",
)
def void_voucher(
    voucher_id: int,
    repository: VoucherRepository = Depends(get_voucher_repository),
) -> VoucherResponse:
    voucher = repository.void(voucher_id, voided_at=utcnow())
    return VoucherResponse.model_validate(VoucherDTO.from_entity(voucher))


@router.post(
    "/{voucher_id}/regenerate-switch-secret",
    response_model=VoucherResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Rotate a voucher's device-switch secret",
)
def regenerate_switch_secret(
    voucher_id: int,
    repository: VoucherRepository = Depends(get_voucher_repository),
) -> VoucherResponse:
    voucher = repository.regenerate_switch_secret(voucher_id, now=utcnow())
    return VoucherResponse.model_validate(VoucherDTO.from_entity(voucher))
