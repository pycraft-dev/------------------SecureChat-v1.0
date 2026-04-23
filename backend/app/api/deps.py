"""FastAPI-зависимости: текущий пользователь, проверка ролей."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.base import get_session
from app.db.models import User, UserRole

_oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


async def get_current_user(
    request: Request,
    token: str | None = Depends(_oauth2),
    db: AsyncSession = Depends(get_session),
) -> User:
    """Извлечь пользователя из JWT access-токена (Authorization: Bearer ...)."""
    if not token:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header.split(" ", 1)[1]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется авторизация")
    try:
        payload = decode_token(token)
    except JWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный токен") from exc
    if payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ожидался access-токен")
    user_id = int(payload.get("sub", "0") or 0)
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Пользователь не найден или заблокирован")
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """Разрешить только администратору."""
    if user.role != UserRole.ADMIN.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Требуются права администратора")
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    """Фабрика зависимости: разрешить доступ пользователям с перечисленными ролями.

    Пример: ``@router.post(..., dependencies=[Depends(require_roles("admin", "worker"))])``
    или в сигнатуре обработчика: ``user = Depends(require_roles("admin"))``.
    """
    allowed: set[str] = {r for r in roles}

    async def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role == UserRole.ADMIN.value:
            return user
        if user.role not in allowed:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Недостаточно прав. Требуется одна из ролей: {sorted(allowed) or ['admin']}",
            )
        return user

    return _dep


def has_any_role(user: User, roles: Iterable[str]) -> bool:
    """Проверить, принадлежит ли роль пользователя к списку (admin всегда имеет доступ)."""
    role = user.role
    return role == UserRole.ADMIN.value or role in set(roles)
