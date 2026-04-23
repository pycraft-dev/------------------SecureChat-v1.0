"""Бизнес-логика модуля "Брак": CRUD + комментарии + фильтры."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.production_models import Defect, DefectComment, DefectStatus
from app.models.schemas import (
    DefectCommentIn,
    DefectCreate,
    DefectUpdate,
)
from app.services.audit_logger import action_name, log_event


class DefectError(Exception):
    """Доменная ошибка модуля брака."""


async def create_defect(
    db: AsyncSession, *, author: User, payload: DefectCreate
) -> Defect:
    """Создать заявку по браку. photo_file_id и description обязательны (проверка в схеме)."""
    defect = Defect(
        author_id=author.id,
        workshop=payload.workshop or "",
        description=payload.description,
        status=DefectStatus.NEW,
        photo_file_id=payload.photo_file_id,
    )
    db.add(defect)
    await db.commit()
    await db.refresh(defect)
    await log_event(
        db,
        action=action_name("defect", "create"),
        user_id=author.id,
        target=f"defect:{defect.id}",
        details={"workshop": defect.workshop, "photo_file_id": defect.photo_file_id},
    )
    return defect


async def update_defect(
    db: AsyncSession,
    *,
    actor: User,
    defect_id: int,
    payload: DefectUpdate,
) -> Defect:
    """Обновить заявку (worker — только свою, admin — любую)."""
    defect = await db.get(Defect, defect_id)
    if defect is None:
        raise DefectError("Заявка не найдена")
    from app.db.models import UserRole  # локально, чтобы избежать циклов

    if actor.role != UserRole.ADMIN.value and defect.author_id != actor.id:
        raise DefectError("Недостаточно прав для редактирования")

    changes: dict[str, Any] = {}
    if payload.description is not None:
        defect.description = payload.description
        changes["description"] = True
    if payload.workshop is not None:
        defect.workshop = payload.workshop
        changes["workshop"] = payload.workshop
    if payload.photo_file_id is not None:
        defect.photo_file_id = payload.photo_file_id
        changes["photo_file_id"] = payload.photo_file_id
    if payload.status is not None:
        defect.status = payload.status
        changes["status"] = payload.status
    defect.updated_at = datetime.now(tz=timezone.utc)
    await db.commit()
    await db.refresh(defect)
    await log_event(
        db,
        action=action_name("defect", "update"),
        user_id=actor.id,
        target=f"defect:{defect.id}",
        details=changes,
    )
    return defect


async def delete_defect(db: AsyncSession, *, actor: User, defect_id: int) -> None:
    """Удалить заявку (admin)."""
    defect = await db.get(Defect, defect_id)
    if defect is None:
        raise DefectError("Заявка не найдена")
    await db.delete(defect)
    await db.commit()
    await log_event(
        db,
        action=action_name("defect", "delete"),
        user_id=actor.id,
        target=f"defect:{defect_id}",
    )


async def add_comment(
    db: AsyncSession,
    *,
    actor: User,
    defect_id: int,
    payload: DefectCommentIn,
) -> DefectComment:
    """Добавить комментарий и при необходимости сменить статус."""
    defect = await db.get(Defect, defect_id)
    if defect is None:
        raise DefectError("Заявка не найдена")

    comment = DefectComment(
        defect_id=defect.id,
        author_id=actor.id,
        text=payload.text,
        status_change=payload.status_change,
        screenshot_file_id=payload.screenshot_file_id,
    )
    db.add(comment)
    if payload.status_change is not None:
        defect.status = payload.status_change
        defect.updated_at = datetime.now(tz=timezone.utc)
    await db.commit()
    await db.refresh(comment)
    await log_event(
        db,
        action=action_name("defect", "comment"),
        user_id=actor.id,
        target=f"defect:{defect.id}",
        details={"status_change": payload.status_change},
    )
    return comment


async def list_defects(
    db: AsyncSession,
    *,
    status: str | None = None,
    workshop: str | None = None,
    author_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 200,
) -> list[tuple[Defect, User | None, int]]:
    """Список заявок с фильтрами + данные автора и количество комментариев."""
    comments_count = (
        select(DefectComment.defect_id, func.count(DefectComment.id).label("cnt"))
        .group_by(DefectComment.defect_id)
        .subquery()
    )
    query = (
        select(Defect, User, func.coalesce(comments_count.c.cnt, 0))
        .join(User, User.id == Defect.author_id, isouter=True)
        .join(comments_count, comments_count.c.defect_id == Defect.id, isouter=True)
    )
    conditions = []
    if status:
        conditions.append(Defect.status == status)
    if workshop:
        conditions.append(Defect.workshop == workshop)
    if author_id is not None:
        conditions.append(Defect.author_id == author_id)
    if date_from:
        conditions.append(Defect.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        conditions.append(Defect.created_at <= datetime.combine(date_to, datetime.max.time()))
    if conditions:
        query = query.where(and_(*conditions))
    query = query.order_by(Defect.created_at.desc()).limit(limit)

    rows = await db.execute(query)
    return [(d, u, int(c or 0)) for d, u, c in rows.all()]


async def get_defect_with_comments(
    db: AsyncSession, defect_id: int
) -> tuple[Defect, User | None, list[DefectComment]] | None:
    """Получить заявку, автора и список комментариев."""
    defect = await db.get(Defect, defect_id)
    if defect is None:
        return None
    author = await db.get(User, defect.author_id)
    rows = await db.execute(
        select(DefectComment)
        .where(DefectComment.defect_id == defect_id)
        .order_by(DefectComment.created_at.asc())
    )
    comments = list(rows.scalars().all())
    return defect, author, comments
