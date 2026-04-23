"""REST-роутер модуля "Правки в схемах"."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, has_any_role, require_roles
from app.db.base import get_session
from app.db.models import User, UserRole
from app.models.schemas import (
    SchemeChangeCreate,
    SchemeChangeOut,
    SchemeChangeUpdate,
    SchemeVersionIn,
    SchemeVersionOut,
)
from app.services import scheme_service
from app.services.notifications import notify
from app.services.scheme_service import SchemeError

router = APIRouter(prefix="/schematics", tags=["schematics"])


def _to_out(scheme, user) -> SchemeChangeOut:
    return SchemeChangeOut(
        id=scheme.id,
        constructor_id=scheme.constructor_id,
        constructor_login=user.login if user else None,
        title=scheme.title,
        description=scheme.description,
        scheme_link=scheme.scheme_link,
        current_version=scheme.current_version,
        current_file_id=scheme.current_file_id,
        approval_status=scheme.approval_status,
        workshop=scheme.workshop,
        created_at=scheme.created_at,
        updated_at=scheme.updated_at,
    )


@router.post("", response_model=SchemeChangeOut, status_code=status.HTTP_201_CREATED)
async def create_scheme(
    payload: SchemeChangeCreate,
    background: BackgroundTasks,
    actor: User = Depends(require_roles(UserRole.CONSTRUCTOR.value)),
    db: AsyncSession = Depends(get_session),
) -> SchemeChangeOut:
    """Создать правку схемы (constructor/admin)."""
    try:
        scheme = await scheme_service.create_scheme(db, constructor=actor, payload=payload)
    except SchemeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    background.add_task(
        notify,
        f"Новая правка схемы #{scheme.id}",
        f"Конструктор: {actor.display_name or actor.login}\n"
        f"Название: {scheme.title}\n"
        f"Описание: {scheme.description[:500]}",
    )
    return _to_out(scheme, actor)


@router.get("", response_model=list[SchemeChangeOut])
async def list_schemes(
    approval_status: str | None = None,
    workshop: str | None = None,
    constructor_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[SchemeChangeOut]:
    """Список правок. constructor видит только свои, admin/worker — все."""
    effective = constructor_id
    if actor.role == UserRole.CONSTRUCTOR.value:
        effective = actor.id

    rows = await scheme_service.list_schemes(
        db,
        approval_status=approval_status,
        constructor_id=effective,
        workshop=workshop,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return [_to_out(s, u) for s, u in rows]


@router.patch("/{scheme_id}", response_model=SchemeChangeOut)
async def update_scheme(
    scheme_id: int,
    payload: SchemeChangeUpdate,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> SchemeChangeOut:
    """Обновить правку."""
    if not has_any_role(actor, (UserRole.CONSTRUCTOR.value,)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
    try:
        scheme = await scheme_service.update_scheme(
            db, actor=actor, scheme_id=scheme_id, payload=payload
        )
    except SchemeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _to_out(scheme, actor)


@router.get("/{scheme_id}/versions", response_model=list[SchemeVersionOut])
async def list_versions(
    scheme_id: int,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[SchemeVersionOut]:
    """Все версии правки."""
    versions = await scheme_service.get_scheme_versions(db, scheme_id)
    return [SchemeVersionOut.model_validate(v) for v in versions]


@router.post(
    "/{scheme_id}/versions",
    response_model=SchemeVersionOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_version(
    scheme_id: int,
    payload: SchemeVersionIn,
    actor: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> SchemeVersionOut:
    """Добавить новую версию схемы."""
    if not has_any_role(actor, (UserRole.CONSTRUCTOR.value,)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
    try:
        version = await scheme_service.add_version(
            db, actor=actor, scheme_id=scheme_id, payload=payload
        )
    except SchemeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SchemeVersionOut.model_validate(version)


@router.delete(
    "/{scheme_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
)
async def delete_scheme(
    scheme_id: int,
    actor: User = Depends(require_roles(UserRole.ADMIN.value)),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Удалить правку (admin)."""
    try:
        await scheme_service.delete_scheme(db, actor=actor, scheme_id=scheme_id)
    except SchemeError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
