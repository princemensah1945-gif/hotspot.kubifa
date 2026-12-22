"""Entities of the templates context."""

from __future__ import annotations

from app.templates.domain.entities.template import (
    BRAND_PLACEHOLDER,
    PORTAL_PLACEHOLDER,
    Template,
    validate_filename,
)

__all__ = [
    "BRAND_PLACEHOLDER",
    "PORTAL_PLACEHOLDER",
    "Template",
    "validate_filename",
]
