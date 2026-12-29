"""SQLAlchemy mapping for durable Celery task execution logs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class TaskRunLogModel(Base):
    """Sanitized history for beat/background task executions."""

    __tablename__ = "task_run_logs"
    __table_args__ = (
        Index("ix_task_run_logs_started_at", "started_at"),
        Index(
            "ix_task_run_logs_task_name_started_at",
            "task_name",
            "started_at",
        ),
        Index(
            "ix_task_run_logs_status_started_at",
            "status",
            "started_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    task_id: Mapped[str] = mapped_column(
        String(128), nullable=False, unique=True
    )
    queue: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    error_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by: Mapped[str] = mapped_column(
        String(32), nullable=False, default="beat"
    )
    triggered_by_admin_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
