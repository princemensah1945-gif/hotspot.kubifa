"""Public branch catalogue, mounted at `/api/v1/public/branches`.

The captive portal uses this to let a customer pick the branch they are
connected to. Only active branches are exposed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from app.branches.application.queries.list_branches import (
    ListBranchesHandler,
    ListBranchesQuery,
)
from app.branches.presentation.http.branch_router import get_list_branches_handler

router = APIRouter(prefix="/public/branches", tags=["public-branches"])


class PublicBranchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    location: str
    timezone: str
    max_clients: int | None
    device_status: str


class PublicBranchListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[PublicBranchResponse]
    total: int
    page: int
    page_size: int


@router.get(
    "",
    response_model=PublicBranchListResponse,
    summary="Active branches available in the captive portal",
)
def list_public_branches(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    handler: ListBranchesHandler = Depends(get_list_branches_handler),
) -> PublicBranchListResponse:
    result = handler.handle(
        ListBranchesQuery(page=page, page_size=page_size, active_only=True)
    )
    return PublicBranchListResponse.model_validate(result)
