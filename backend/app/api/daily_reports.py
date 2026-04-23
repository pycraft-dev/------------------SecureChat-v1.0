"""REST-роутер модуля "Ежедневный отчёт"."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.base import get_session
from app.db.models import User, UserRole
from app.models.schemas import (
    DailyReportCreate,
    DailyReportOut,
    DailyReportUpdate,
    DailyTaskItem,
)
from app.services import daily_report_service
from app.services.daily_report_service import DailyReportError
from app.services.notifications import notify

router = APIRouter(prefix="/daily-reports", tags=["daily_reports"])


def _to_out(report, user) -> DailyReportOut:
    tasks_raw = report.tasks or []
    tasks: list[DailyTaskItem] = []
    for item in tasks_raw:
        if isinstance(item, dict):
            try:
                tasks.append(DailyTaskItem(**item))
            except Exception:  # noqa: BLE001
                continue
    return DailyReportOut(
        id=report.id,
        employee_id=report.employee_id,
        employee_login=user.login if user else None,
        report_date=report.report_date,
        tasks=tasks,
        status=report.status,
        submitted_at=report.submitted_at,
        created_at=report.created_at,
        updated_at=report.updated_at,
    )


@router.post("", response_model=DailyReportOut, status_code=status.HTTP_201_CREATED)
async def upsert_report(
    payload: DailyReportCreate,
    actor: User = Depends(require_roles(UserRole.WORKER.value, UserRole.CONSTRUCTOR.value)),
    db: AsyncSession = Depends(get_session),
) -> DailyReportOut:
    """Создать или обновить отчёт за дату (черновик)."""
    try:
        report = await daily_report_service.upsert_report(db, employee=actor, payload=payload)
    except DailyReportError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _to_out(report, actor)


@router.get("", response_model=list[DailyReportOut])
async def list_reports(
    status_: str | None = Query(default=None, alias="status"),
    employee_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DailyReportOut]:
    """Список отчётов. Обычный пользователь видит только свои."""
    effective = employee_id
    if actor.role != UserRole.ADMIN.value:
        effective = actor.id
    rows = await daily_report_service.list_reports(
        db,
        employee_id=effective,
        status=status_,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return [_to_out(r, u) for r, u in rows]


@router.patch("/{report_id}", response_model=DailyReportOut)
async def update_report(
    report_id: int,
    payload: DailyReportUpdate,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DailyReportOut:
    """Обновить отчёт (сотрудник — свой, admin — любой)."""
    try:
        report = await daily_report_service.update_report(
            db, actor=actor, report_id=report_id, payload=payload
        )
    except DailyReportError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _to_out(report, actor)


@router.post("/{report_id}/submit", response_model=DailyReportOut)
async def submit_report(
    report_id: int,
    background: BackgroundTasks,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DailyReportOut:
    """Отправить отчёт на утверждение."""
    try:
        report = await daily_report_service.submit_report(
            db, actor=actor, report_id=report_id
        )
    except DailyReportError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    background.add_task(
        notify,
        f"Ежедневный отчёт #{report.id} отправлен",
        f"Сотрудник: {actor.display_name or actor.login}\n"
        f"Дата: {report.report_date.isoformat()}",
    )
    return _to_out(report, actor)


@router.delete(
    "/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
)
async def delete_report(
    report_id: int,
    actor: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Удалить отчёт (admin)."""
    try:
        await daily_report_service.delete_report(db, actor=actor, report_id=report_id)
    except DailyReportError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
