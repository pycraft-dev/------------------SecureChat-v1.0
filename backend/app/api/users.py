"""REST-роутер пользователей: /users (список)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.base import get_session
from app.db.models import User
from app.models.schemas import UserOut
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
async def list_users(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    """Список всех пользователей (для отображения контактов)."""
    users = await user_service.list_users(db)
    return [UserOut.model_validate(u) for u in users]


@router.get("/me", response_model=UserOut)
async def me(current: User = Depends(get_current_user)) -> UserOut:
    """Данные текущего пользователя."""
    return UserOut.model_validate(current)
