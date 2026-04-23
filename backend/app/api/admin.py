"""Админ-роутер: управление пользователями и просмотр аудита."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.db.base import get_session
from app.db.models import AuditEvent, User
from app.models.schemas import (
    AuditEventOut,
    DesktopReleaseCreate,
    DesktopReleaseOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import release_service, user_service

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    """Создать нового пользователя."""
    try:
        user = await user_service.create_user(db, payload, actor_id=actor.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    """Обновить данные пользователя / сбросить пароль / (раз)блокировать."""
    try:
        user = await user_service.update_user(db, user_id, payload, actor_id=actor.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return UserOut.model_validate(user)


@router.get("/audit", response_model=list[AuditEventOut])
async def audit_log(
    limit: int = Query(200, ge=1, le=2000),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[AuditEventOut]:
    """Получить последние N записей аудита."""
    rows = await db.execute(select(AuditEvent).order_by(AuditEvent.ts.desc()).limit(limit))
    return [AuditEventOut.model_validate(r) for r in rows.scalars().all()]


@router.get("/releases/desktop/current", response_model=DesktopReleaseOut | None)
async def get_current_desktop_release(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> DesktopReleaseOut | None:
    """Получить активный релиз desktop-клиента (для админ-панели)."""
    release = await release_service.get_active_release(db)
    if release is None:
        return None
    return DesktopReleaseOut.model_validate(release)


@router.post(
    "/releases/desktop/publish",
    response_model=DesktopReleaseOut,
    status_code=status.HTTP_201_CREATED,
)
async def publish_desktop_release(
    payload: DesktopReleaseCreate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> DesktopReleaseOut:
    """Опубликовать новый релиз desktop-клиента для автообновления."""
    try:
        release = await release_service.publish_release(db, payload=payload, actor_id=actor.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return DesktopReleaseOut.model_validate(release)
