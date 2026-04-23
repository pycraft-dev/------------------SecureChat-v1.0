"""REST-роутер модуля "Брак"."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, has_any_role, require_roles
from app.db.base import get_session
from app.db.models import User, UserRole
from app.models.schemas import (
    DefectCommentIn,
    DefectCommentOut,
    DefectCreate,
    DefectOut,
    DefectUpdate,
)
from app.services import defect_service
from app.services.defect_service import DefectError
from app.services.notifications import notify

router = APIRouter(prefix="/defects", tags=["defects"])


def _to_out(defect, author, comments_count: int) -> DefectOut:
    return DefectOut(
        id=defect.id,
        author_id=defect.author_id,
        author_login=author.login if author else None,
        author_display_name=(author.display_name or author.login) if author else None,
        workshop=defect.workshop,
        description=defect.description,
        status=defect.status,
        photo_file_id=defect.photo_file_id,
        created_at=defect.created_at,
        updated_at=defect.updated_at,
        comments_count=comments_count,
    )


@router.post("", response_model=DefectOut, status_code=status.HTTP_201_CREATED)
async def create_defect(
    payload: DefectCreate,
    background: BackgroundTasks,
    actor: User = Depends(require_roles(UserRole.WORKER.value, UserRole.CONSTRUCTOR.value)),
    db: AsyncSession = Depends(get_session),
) -> DefectOut:
    """Создать заявку (worker/admin; constructor тоже может)."""
    try:
        defect = await defect_service.create_defect(db, author=actor, payload=payload)
    except DefectError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    background.add_task(
        notify,
        f"Новая заявка по браку #{defect.id}",
        f"Автор: {actor.display_name or actor.login}\n"
        f"Участок: {defect.workshop or '—'}\n"
        f"Описание: {defect.description[:500]}",
    )
    return _to_out(defect, actor, 0)


@router.get("", response_model=list[DefectOut])
async def list_defects(
    status_: str | None = Query(default=None, alias="status"),
    workshop: str | None = None,
    author_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DefectOut]:
    """Список заявок. worker видит только свои, admin/constructor — все."""
    effective_author = author_id
    if actor.role == UserRole.WORKER.value:
        effective_author = actor.id

    rows = await defect_service.list_defects(
        db,
        status=status_,
        workshop=workshop,
        author_id=effective_author,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return [_to_out(d, u, c) for d, u, c in rows]


@router.get("/{defect_id}", response_model=dict)
async def get_defect(
    defect_id: int,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """Подробности заявки + комментарии."""
    result = await defect_service.get_defect_with_comments(db, defect_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    defect, author, comments = result
    if actor.role == UserRole.WORKER.value and defect.author_id != actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Нет доступа")
    return {
        "defect": _to_out(defect, author, len(comments)).model_dump(mode="json"),
        "comments": [DefectCommentOut.model_validate(c).model_dump(mode="json") for c in comments],
    }


@router.patch("/{defect_id}", response_model=DefectOut)
async def update_defect(
    defect_id: int,
    payload: DefectUpdate,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DefectOut:
    """Обновить заявку."""
    if not has_any_role(actor, (UserRole.WORKER.value, UserRole.CONSTRUCTOR.value)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
    try:
        defect = await defect_service.update_defect(
            db, actor=actor, defect_id=defect_id, payload=payload
        )
    except DefectError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _to_out(defect, actor, 0)


@router.post(
    "/{defect_id}/comments",
    response_model=DefectCommentOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_comment(
    defect_id: int,
    payload: DefectCommentIn,
    background: BackgroundTasks,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DefectCommentOut:
    """Добавить комментарий (и при необходимости сменить статус)."""
    try:
        comment = await defect_service.add_comment(
            db, actor=actor, defect_id=defect_id, payload=payload
        )
    except DefectError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if payload.status_change:
        background.add_task(
            notify,
            f"Заявка #{defect_id}: статус -> {payload.status_change}",
            f"Автор действия: {actor.display_name or actor.login}\n"
            f"Комментарий: {payload.text[:400]}",
        )
    return DefectCommentOut.model_validate(comment)


@router.delete(
    "/{defect_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
)
async def delete_defect(
    defect_id: int,
    actor: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Удалить заявку (admin)."""
    try:
        await defect_service.delete_defect(db, actor=actor, defect_id=defect_id)
    except DefectError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
