"""ListPlans query."""

from __future__ import annotations

from dataclasses import dataclass

from app.plans.application.dto import PlanDTO, PlanPage, PlanSummaryDTO
from app.plans.domain.repositories.plan_repository import PlanRepository

MAX_PAGE_SIZE = 200


@dataclass(frozen=True, slots=True)
class ListPlansQuery:
    page: int = 1
    page_size: int = 50
    active_only: bool = False
    branch_id: int | None = None


class ListPlansHandler:
    """Return one page of plans, optionally restricted to active ones."""

    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def handle(self, query: ListPlansQuery) -> PlanPage:
        page = max(1, query.page)
        page_size = min(max(1, query.page_size), MAX_PAGE_SIZE)

        items, total = self._repository.list(
            active_only=query.active_only,
            branch_id=query.branch_id,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        summary_total, summary_active = self._repository.summary()
        return PlanPage(
            items=[PlanDTO.from_entity(plan) for plan in items],
            total=total,
            page=page,
            page_size=page_size,
            summary=PlanSummaryDTO(
                total=summary_total,
                active=summary_active,
                inactive=summary_total - summary_active,
            ),
        )
