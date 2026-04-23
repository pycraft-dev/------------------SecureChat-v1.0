"""Бизнес-логика модуля "Правки в схемах": CRUD + версии + согласование."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole
from app.db.production_models import (
    SchemeApprovalStatus,
    SchemeChange,
    SchemeVersion,
)
from app.models.schemas import (
    SchemeChangeCreate,
    SchemeChangeUpdate,
    SchemeVersionIn,
)
from app.services.audit_logger import action_name, log_event


class SchemeError(Exception):
    """Доменная ошибка модуля схем."""


async def create_scheme(
    db: AsyncSession, *, constructor: User, payload: SchemeChangeCreate
) -> SchemeChange:
    """Создать правку схемы от имени конструктора (admin тоже допускается)."""
    scheme = SchemeChange(
        constructor_id=constructor.id,
        title=payload.title,
        description=payload.description or "",
        scheme_link=payload.scheme_link,
        current_version=1,
        current_file_id=payload.file_id,
        approval_status=SchemeApprovalStatus.DRAFT,
        workshop=payload.workshop or "",
    )
    db.add(scheme)
    await db.flush()

    if payload.file_id is not None:
        version = SchemeVersion(
            scheme_id=scheme.id,
            version_number=1,
            file_id=payload.file_id,
            notes="Исходная версия",
            uploaded_by=constructor.id,
        )
        db.add(version)

    await db.commit()
    await db.refresh(scheme)
    await log_event(
        db,
        action=action_name("scheme", "create"),
        user_id=constructor.id,
        target=f"scheme:{scheme.id}",
        details={"title": scheme.title},
    )
    return scheme


async def update_scheme(
    db: AsyncSession,
    *,
    actor: User,
    scheme_id: int,
    payload: SchemeChangeUpdate,
) -> SchemeChange:
    """Обновить правку (constructor — только свою, admin — любую)."""
    scheme = await db.get(SchemeChange, scheme_id)
    if scheme is None:
        raise SchemeError("Правка не найдена")
    if actor.role != UserRole.ADMIN.value and scheme.constructor_id != actor.id:
        raise SchemeError("Недостаточно прав для редактирования")

    changes: dict[str, Any] = {}
    if payload.title is not None:
        scheme.title = payload.title
        changes["title"] = payload.title
    if payload.description is not None:
        scheme.description = payload.description
        changes["description"] = True
    if payload.scheme_link is not None:
        scheme.scheme_link = payload.scheme_link
        changes["scheme_link"] = payload.scheme_link
    if payload.workshop is not None:
        scheme.workshop = payload.workshop
        changes["workshop"] = payload.workshop
    if payload.approval_status is not None:
        if actor.role != UserRole.ADMIN.value:
            raise SchemeError("Согласовывать может только администратор")
        scheme.approval_status = payload.approval_status
        changes["approval_status"] = payload.approval_status
    scheme.updated_at = datetime.now(tz=timezone.utc)
    await db.commit()
    await db.refresh(scheme)
    await log_event(
        db,
        action=action_name("scheme", "update"),
        user_id=actor.id,
        target=f"scheme:{scheme.id}",
        details=changes,
    )
    return scheme


async def add_version(
    db: AsyncSession,
    *,
    actor: User,
    scheme_id: int,
    payload: SchemeVersionIn,
) -> SchemeVersion:
    """Добавить новую версию файла схемы."""
    scheme = await db.get(SchemeChange, scheme_id)
    if scheme is None:
        raise SchemeError("Правка не найдена")
    if actor.role != UserRole.ADMIN.value and scheme.constructor_id != actor.id:
        raise SchemeError("Недостаточно прав")

    scheme.current_version = (scheme.current_version or 0) + 1
    scheme.current_file_id = payload.file_id or scheme.current_file_id
    scheme.updated_at = datetime.now(tz=timezone.utc)

    version = SchemeVersion(
        scheme_id=scheme.id,
        version_number=scheme.current_version,
        file_id=payload.file_id,
        notes=payload.notes or "",
        uploaded_by=actor.id,
    )
    db.add(version)
    await db.commit()
    await db.refresh(version)
    await log_event(
        db,
        action=action_name("scheme", "version"),
        user_id=actor.id,
        target=f"scheme:{scheme.id}",
        details={"version": scheme.current_version},
    )
    return version


async def delete_scheme(db: AsyncSession, *, actor: User, scheme_id: int) -> None:
    """Удалить правку (admin)."""
    scheme = await db.get(SchemeChange, scheme_id)
    if scheme is None:
        raise SchemeError("Правка не найдена")
    await db.delete(scheme)
    await db.commit()
    await log_event(
        db,
        action=action_name("scheme", "delete"),
        user_id=actor.id,
        target=f"scheme:{scheme_id}",
    )


async def list_schemes(
    db: AsyncSession,
    *,
    approval_status: str | None = None,
    constructor_id: int | None = None,
    workshop: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 200,
) -> list[tuple[SchemeChange, User | None]]:
    """Список правок с фильтрами."""
    query = select(SchemeChange, User).join(
        User, User.id == SchemeChange.constructor_id, isouter=True
    )
    conditions = []
    if approval_status:
        conditions.append(SchemeChange.approval_status == approval_status)
    if constructor_id is not None:
        conditions.append(SchemeChange.constructor_id == constructor_id)
    if workshop:
        conditions.append(SchemeChange.workshop == workshop)
    if date_from:
        conditions.append(SchemeChange.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        conditions.append(SchemeChange.created_at <= datetime.combine(date_to, datetime.max.time()))
    if conditions:
        query = query.where(and_(*conditions))
    query = query.order_by(SchemeChange.created_at.desc()).limit(limit)
    rows = await db.execute(query)
    return [(s, u) for s, u in rows.all()]


async def get_scheme_versions(db: AsyncSession, scheme_id: int) -> list[SchemeVersion]:
    """Вернуть все версии правки по возрастанию номера."""
    rows = await db.execute(
        select(SchemeVersion)
        .where(SchemeVersion.scheme_id == scheme_id)
        .order_by(SchemeVersion.version_number.asc())
    )
    return list(rows.scalars().all())
