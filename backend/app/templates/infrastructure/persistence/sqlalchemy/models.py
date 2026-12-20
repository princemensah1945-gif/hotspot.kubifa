"""SQLAlchemy mapping for `hotspot_templates`."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class TemplateModel(Base):
    __tablename__ = "hotspot_templates"
    __table_args__ = (
        UniqueConstraint("name", name="uq_hotspot_templates_name"),
        UniqueConstraint("filename", name="uq_hotspot_templates_filename"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    #: RouterOS file name, e.g. `login.html` - always a bare file name.
    filename: Mapped[str] = mapped_column(String(120), nullable=False)
    #: Raw HTML, still containing `{{PORTAL_BASE_URL}}`.
    content: Mapped[str] = mapped_column(Text, nullable=False)
    #: Seeded from the repo; cannot be deleted (403), but can be edited.
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    #: SHA-256 of `content`; kept in sync on every save for cheap lookups.
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<TemplateModel id={self.id} filename={self.filename!r}>"
