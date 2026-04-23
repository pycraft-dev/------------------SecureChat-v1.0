"""ORM-модели модулей производственного учёта: брак, правки схем, ежедневные отчёты."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models import BigIntPk


class DefectStatus:
    """Статусы заявки по браку."""

    NEW = "new"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REJECTED = "rejected"
    ALL = (NEW, IN_PROGRESS, RESOLVED, REJECTED)


class SchemeApprovalStatus:
    """Статусы согласования правок схем."""

    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ALL = (DRAFT, PENDING, APPROVED, REJECTED)


class DailyReportStatus:
    """Статусы ежедневного отчёта."""

    DRAFT = "draft"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    ALL = (DRAFT, SUBMITTED, ACCEPTED)


class Defect(Base):
    """Заявка по браку."""

    __tablename__ = "defects"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workshop: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=DefectStatus.NEW, index=True)
    photo_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_defects_status_created", "status", "created_at"),
        Index("ix_defects_workshop", "workshop"),
    )


class DefectComment(Base):
    """Комментарий/трекинг статуса заявки по браку."""

    __tablename__ = "defect_comments"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    defect_id: Mapped[int] = mapped_column(
        ForeignKey("defects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status_change: Mapped[str | None] = mapped_column(String(16), nullable=True)
    screenshot_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SchemeChange(Base):
    """Правка в схеме (конструктор -> согласование -> утверждение)."""

    __tablename__ = "scheme_changes"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    constructor_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    scheme_link: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    current_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    approval_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=SchemeApprovalStatus.DRAFT, index=True
    )
    workshop: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_scheme_changes_status_created", "approval_status", "created_at"),
    )


class SchemeVersion(Base):
    """История версий схемы."""

    __tablename__ = "scheme_versions"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    scheme_id: Mapped[int] = mapped_column(
        ForeignKey("scheme_changes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    uploaded_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_scheme_versions_scheme", "scheme_id", "version_number"),
    )


class DailyReport(Base):
    """Ежедневный отчёт сотрудника."""

    __tablename__ = "daily_reports"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_date: Mapped[datetime] = mapped_column(Date, nullable=False, index=True)
    tasks: Mapped[list | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DailyReportStatus.DRAFT, index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_daily_reports_employee_date", "employee_id", "report_date"),
    )
