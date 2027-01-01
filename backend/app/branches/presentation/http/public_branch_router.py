"""Public branch catalogue, mounted at `/api/v1/public/branches`.

The captive portal uses this to let a customer pick the branch they are
connected to. Only active branches are exposed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from app.branches.application.queries.list_branches import (
    ListBranchesHandler,
    ListBranchesQuery,
)
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.domain.services.portal_identity import (
    branch_portal_path,
    is_valid_portal_key,
)
from app.branches.presentation.http.branch_router import (
    get_branch_repository,
    get_list_branches_handler,
)
from app.core.config import get_settings

router = APIRouter(prefix="/public/branches", tags=["public-branches"])


class PublicBranchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    location: str
    timezone: str
    max_clients: int | None
    device_status: str
    branch_slug: str = ""
    portal_key: str = ""
    portal_token: str = ""
    portal_url: str = ""
    portal_path: str = ""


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
    base = get_settings().portal_base_url.rstrip("/")
    return PublicBranchListResponse(
        items=[
            PublicBranchResponse(
                **_portal_response(item).model_dump(exclude={"portal_url", "portal_path"}),
                portal_path=branch_portal_path(item.branch_slug, item.portal_key),
                portal_url=(
                    f"{base}{branch_portal_path(item.branch_slug, item.portal_key)}"
                ),
            )
            for item in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
    )


def _portal_response(branch) -> PublicBranchResponse:
    path = branch_portal_path(branch.branch_slug, branch.portal_key)
    return PublicBranchResponse(
        id=int(branch.id or 0),
        name=branch.name,
        location=branch.location,
        timezone=branch.timezone,
        max_clients=branch.max_clients,
        device_status=branch.device_status,
        branch_slug=branch.branch_slug,
        portal_key=branch.portal_key,
        portal_token=branch.portal_key,
        portal_path=path,
        portal_url=f"{get_settings().portal_base_url.rstrip('/')}{path}",
    )


@router.get(
    "/legacy/{branch_id}",
    response_model=PublicBranchResponse,
    summary="Resolve the non-guessable portal identity for a legacy branch id",
)
def legacy_branch_portal(
    branch_id: int,
    branches: BranchRepository = Depends(get_branch_repository),
) -> PublicBranchResponse:
    branch = branches.get(branch_id)
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    return _portal_response(branch)


@router.get(
    "/{branch_slug}/{portal_key}",
    response_model=PublicBranchResponse,
    summary="Resolve a public branch portal by slug and exact 32-character key",
)
def get_public_branch_portal(
    branch_slug: str,
    portal_key: str,
    branches: BranchRepository = Depends(get_branch_repository),
) -> PublicBranchResponse:
    if not is_valid_portal_key(portal_key):
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    branch = branches.get_by_portal(
        branch_slug=branch_slug, portal_key=portal_key
    )
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    return _portal_response(branch)
