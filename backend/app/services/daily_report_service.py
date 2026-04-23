"""Бизнес-логика модуля "Ежедневный отчёт"."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole
from app.db.production_models import DailyReport, DailyReportStatus
from app.models.schemas import (
    DailyReportCreate,
    DailyReportUpdate,
    DailyTaskItem,
)
from app.services.audit_logger import action_name, log_event


class DailyReportError(Exception):
    """Доменная ошибка модуля отчётов."""


def _tasks_to_db(tasks: list[DailyTaskItem] | None) -> list[dict[str, Any]] | None:
    if tasks is None:
        return None
    return [t.model_dump() for t in tasks]


async def upsert_report(
    db: AsyncSession, *, employee: User, payload: DailyReportCreate
) -> DailyReport:
    """Создать или обновить черновик отчёта за дату."""
    existing = await db.scalar(
        select(DailyReport).where(
            and_(
                DailyReport.employee_id == employee.id,
                DailyReport.report_date == payload.report_date,
            )
        )
    )
    if existing is None:
        report = DailyReport(
            employee_id=employee.id,
            report_date=payload.report_date,
            tasks=_tasks_to_db(payload.tasks),
            status=DailyReportStatus.DRAFT,
        )
        db.add(report)
        action = "create"
    else:
        existing.tasks = _tasks_to_db(payload.tasks) or []
        existing.updated_at = datetime.now(tz=timezone.utc)
        report = existing
        action = "update"

    await db.commit()
    await db.refresh(report)
    await log_event(
        db,
        action=action_name("daily_report", action),
        user_id=employee.id,
        target=f"daily_report:{report.id}",
        details={"date": payload.report_date.isoformat()},
    )
    return report


async def update_report(
    db: AsyncSession,
    *,
    actor: User,
    report_id: int,
    payload: DailyReportUpdate,
) -> DailyReport:
    """Обновить отчёт (worker — только свой, admin — любой)."""
    report = await db.get(DailyReport, report_id)
    if report is None:
        raise DailyReportError("Отчёт не найден")
    if actor.role != UserRole.ADMIN.value and report.employee_id != actor.id:
        raise DailyReportError("Недостаточно прав")

    changes: dict[str, Any] = {}
    if payload.tasks is not None:
        report.tasks = _tasks_to_db(payload.tasks) or []
        changes["tasks"] = len(payload.tasks)
    if payload.status is not None:
        report.status = payload.status
        if payload.status == DailyReportStatus.SUBMITTED and report.submitted_at is None:
            report.submitted_at = datetime.now(tz=timezone.utc)
        changes["status"] = payload.status
    report.updated_at = datetime.now(tz=timezone.utc)
    await db.commit()
    await db.refresh(report)
    await log_event(
        db,
        action=action_name("daily_report", "update"),
        user_id=actor.id,
        target=f"daily_report:{report.id}",
        details=changes,
    )
    return report


async def submit_report(
    db: AsyncSession, *, actor: User, report_id: int
) -> DailyReport:
    """Отправить отчёт на утверждение."""
    report = await db.get(DailyReport, report_id)
    if report is None:
        raise DailyReportError("Отчёт не найден")
    if actor.role != UserRole.ADMIN.value and report.employee_id != actor.id:
        raise DailyReportError("Недостаточно прав")
    report.status = DailyReportStatus.SUBMITTED
    report.submitted_at = datetime.now(tz=timezone.utc)
    report.updated_at = report.submitted_at
    await db.commit()
    await db.refresh(report)
    await log_event(
        db,
        action=action_name("daily_report", "submit"),
        user_id=actor.id,
        target=f"daily_report:{report.id}",
    )
    return report


async def list_reports(
    db: AsyncSession,
    *,
    employee_id: int | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 200,
) -> list[tuple[DailyReport, User | None]]:
    """Список отчётов с фильтрами."""
    query = select(DailyReport, User).join(
        User, User.id == DailyReport.employee_id, isouter=True
    )
    conditions = []
    if employee_id is not None:
        conditions.append(DailyReport.employee_id == employee_id)
    if status:
        conditions.append(DailyReport.status == status)
    if date_from:
        conditions.append(DailyReport.report_date >= date_from)
    if date_to:
        conditions.append(DailyReport.report_date <= date_to)
    if conditions:
        query = query.where(and_(*conditions))
    query = query.order_by(DailyReport.report_date.desc(), DailyReport.id.desc()).limit(limit)
    rows = await db.execute(query)
    return [(r, u) for r, u in rows.all()]


async def delete_report(db: AsyncSession, *, actor: User, report_id: int) -> None:
    """Удалить отчёт (admin)."""
    report = await db.get(DailyReport, report_id)
    if report is None:
        raise DailyReportError("Отчёт не найден")
    await db.delete(report)
    await db.commit()
    await log_event(
        db,
        action=action_name("daily_report", "delete"),
        user_id=actor.id,
        target=f"daily_report:{report_id}",
    )
