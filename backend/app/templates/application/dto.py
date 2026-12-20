"""Application DTOs for the templates context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.templates.domain.entities.template import Template


@dataclass(frozen=True, slots=True)
class TemplateDTO:
    id: int
    name: str
    filename: str
    #: Raw stored content, still containing `{{PORTAL_BASE_URL}}`.
    content: str
    #: Content with the portal URL injected (what an upload/apply pushes).
    rendered: str
    is_default: bool
    #: SHA-256 and MD5 of the raw content.
    hash: str
    md5: str
    byte_size: int
    line_count: int
    placeholder_count: int
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(cls, template: Template, portal_base_url: str) -> "TemplateDTO":
        if template.id is None:
            raise ValueError("Template must be persisted before it can be returned.")
        return cls(
            id=template.id,
            name=template.name,
            filename=template.filename,
            content=template.content,
            rendered=template.render(portal_base_url),
            is_default=template.is_default,
            hash=template.hash,
            md5=template.md5,
            byte_size=template.byte_size,
            line_count=template.line_count,
            placeholder_count=template.portal_placeholder_count,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )


@dataclass(frozen=True, slots=True)
class TemplateApplyTargetDTO:
    device_id: int
    host_ip: str
    ok: bool
    bytes_written: int
    error: str | None


@dataclass(frozen=True, slots=True)
class TemplateApplyResultDTO:
    template_id: int
    filename: str
    portal_base_url: str
    applied: int
    results: list[TemplateApplyTargetDTO]
