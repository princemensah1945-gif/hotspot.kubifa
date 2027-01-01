"""Idempotent startup backfill for branch public portal identities."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.branches.domain.services.portal_identity import (
    generate_portal_key,
    slugify_branch_name,
)
from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.shared.persistence.base import session_scope

logger = logging.getLogger(__name__)


def ensure_branch_portal_identities() -> int:
    """Backfill ``branch_slug`` and ``portal_key`` for legacy branch rows."""
    updated = 0
    try:
        with session_scope() as session:
            rows = (
                session.execute(
                    select(BranchModel).where(
                        (BranchModel.branch_slug.is_(None))
                        | (BranchModel.branch_slug == "")
                        | (BranchModel.portal_key.is_(None))
                        | (BranchModel.portal_key == "")
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                return 0
            used_slugs = {
                str(value)
                for value in session.execute(
                    select(BranchModel.branch_slug).where(
                        BranchModel.branch_slug.is_not(None)
                    )
                ).scalars()
                if value
            }
            used_keys = {
                str(value)
                for value in session.execute(
                    select(BranchModel.portal_key).where(
                        BranchModel.portal_key.is_not(None)
                    )
                ).scalars()
                if value
            }
            for model in rows:
                if not (model.branch_slug or "").strip():
                    base = slugify_branch_name(model.name)
                    candidate = base
                    suffix = 2
                    while candidate in used_slugs:
                        tail = f"-{suffix}"
                        candidate = f"{base[: 64 - len(tail)]}{tail}"
                        suffix += 1
                    model.branch_slug = candidate
                    used_slugs.add(candidate)
                if not (model.portal_key or "").strip():
                    key = generate_portal_key()
                    while key in used_keys:
                        key = generate_portal_key()
                    model.portal_key = key
                    used_keys.add(key)
                updated += 1
        return updated
    except SQLAlchemyError:
        logger.warning(
            "Branch portal identity backfill skipped: schema not ready or unavailable.",
            exc_info=True,
        )
        return 0
