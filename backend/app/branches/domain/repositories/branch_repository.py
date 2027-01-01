"""Branch repository port."""

from __future__ import annotations

from typing import Protocol

from app.branches.domain.entities.branch import Branch


class BranchRepository(Protocol):
    def add(self, branch: Branch) -> Branch:
        """Persist a new branch."""
        ...

    def update(self, branch: Branch) -> Branch:
        """Persist changes; raises `BranchNotFound`."""
        ...

    def delete(self, branch_id: int) -> None:
        """Remove a branch; raises `BranchNotFound` / `BranchInUse`."""
        ...

    def get(self, branch_id: int) -> Branch | None: ...

    def get_by_portal(
        self, *, branch_slug: str, portal_key: str
    ) -> Branch | None:
        """Resolve a branch by its exact public slug + 32-char portal key."""
        ...

    def regenerate_portal_key(self, branch_id: int) -> Branch:
        """Replace the branch's portal key with a fresh 32-char token."""
        ...

    def list(
        self, *, active_only: bool, search: str | None, offset: int, limit: int
    ) -> tuple[list[Branch], int]:
        """Return ``(items, total)`` for the requested page."""
        ...

    def summary(self) -> tuple[int, int]:
        """Return ``(total, active)`` across every branch."""
        ...
