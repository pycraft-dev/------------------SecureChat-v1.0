"""REST-роутер экспорта: /export/defects, /export/schemes, /export/daily-reports."""
from __future__ import annotations

import urllib.parse
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.base import get_session
from app.db.models import User, UserRole
from app.services import daily_report_service, defect_service, export_service, scheme_service

router = APIRouter(prefix="/export", tags=["export"])

_FormatLiteral = Literal["xlsx", "pdf"]


def _build_response(
    *,
    fmt: _FormatLiteral,
    data: bytes,
    base_name: str,
) -> Response:
    """Подготовить Response с корректным Content-Disposition."""
    if fmt == "xlsx":
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    else:
        mime = "application/pdf"
        ext = "pdf"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{base_name}_{stamp}.{ext}"
    filename_q = urllib.parse.quote(filename)
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename_q}"},
    )


def _export(
    title: str,
    headers: list[str],
    rows: list[list],
    fmt: _FormatLiteral,
) -> bytes:
    if fmt == "xlsx":
        return export_service.build_xlsx(title=title, headers=headers, rows=rows)
    return export_service.build_pdf(title=title, headers=headers, rows=rows)


@router.get("/defects")
async def export_defects(
    fmt: _FormatLiteral = Query(default="xlsx", alias="format"),
    date_from: date | None = None,
    date_to: date | None = None,
    status_: str | None = Query(default=None, alias="status"),
    author_id: int | None = None,
    workshop: str | None = None,
    _: User = Depends(require_roles(UserRole.ADMIN.value, UserRole.CONSTRUCTOR.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Экспорт заявок по браку в .xlsx или .pdf."""
    rows = await defect_service.list_defects(
        db,
        status=status_,
        workshop=workshop,
        author_id=author_id,
        date_from=date_from,
        date_to=date_to,
        limit=5000,
    )
    data = _export(
        "Отчёт: брак",
        export_service.defects_headers(),
        export_service.defects_rows(rows),
        fmt,
    )
    return _build_response(fmt=fmt, data=data, base_name="defects")


@router.get("/schemes")
async def export_schemes(
    fmt: _FormatLiteral = Query(default="xlsx", alias="format"),
    date_from: date | None = None,
    date_to: date | None = None,
    approval_status: str | None = None,
    constructor_id: int | None = None,
    workshop: str | None = None,
    _: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Экспорт правок схем."""
    rows = await scheme_service.list_schemes(
        db,
        approval_status=approval_status,
        constructor_id=constructor_id,
        workshop=workshop,
        date_from=date_from,
        date_to=date_to,
        limit=5000,
    )
    data = _export(
        "Отчёт: правки схем",
        export_service.schemes_headers(),
        export_service.schemes_rows(rows),
        fmt,
    )
    return _build_response(fmt=fmt, data=data, base_name="schemes")


@router.get("/daily-reports")
async def export_daily_reports(
    fmt: _FormatLiteral = Query(default="xlsx", alias="format"),
    date_from: date | None = None,
    date_to: date | None = None,
    status_: str | None = Query(default=None, alias="status"),
    employee_id: int | None = None,
    _: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Экспорт ежедневных отчётов."""
    rows = await daily_report_service.list_reports(
        db,
        employee_id=employee_id,
        status=status_,
        date_from=date_from,
        date_to=date_to,
        limit=5000,
    )
    data = _export(
        "Отчёт: ежедневные отчёты",
        export_service.daily_reports_headers(),
        export_service.daily_reports_rows(rows),
        fmt,
    )
    return _build_response(fmt=fmt, data=data, base_name="daily_reports")


@router.get("/summary")
async def export_summary(
    _: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """Мини-сводка для дашборда (кол-ва по статусам)."""
    from sqlalchemy import func, select
    from app.db.production_models import Defect, DailyReport, SchemeChange

    defect_stats = await db.execute(
        select(Defect.status, func.count(Defect.id)).group_by(Defect.status)
    )
    scheme_stats = await db.execute(
        select(SchemeChange.approval_status, func.count(SchemeChange.id)).group_by(
            SchemeChange.approval_status
        )
    )
    report_stats = await db.execute(
        select(DailyReport.status, func.count(DailyReport.id)).group_by(DailyReport.status)
    )
    return {
        "defects": {k: v for k, v in defect_stats.all()},
        "schemes": {k: v for k, v in scheme_stats.all()},
        "daily_reports": {k: v for k, v in report_stats.all()},
    }
