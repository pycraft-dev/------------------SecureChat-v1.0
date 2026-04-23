"""Бизнес-логика пользователей (админ-операции + выборки)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import audit
from app.core.security import hash_password
from app.db.models import User, UserRole
from app.models.schemas import UserCreate, UserUpdate


async def list_users(db: AsyncSession) -> list[User]:
    """Список всех активных пользователей."""
    rows = await db.execute(select(User).order_by(User.display_name, User.login))
    return list(rows.scalars().all())


async def create_user(db: AsyncSession, payload: UserCreate, actor_id: int | None = None) -> User:
    """Создать пользователя (админ)."""
    existing = await db.scalar(select(User).where(User.login == payload.login))
    if existing is not None:
        raise ValueError("Логин уже занят")
    user = User(
        login=payload.login,
        display_name=payload.display_name or payload.login,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    audit("admin.user_create", user_id=actor_id, target=user.login)
    return user


async def update_user(
    db: AsyncSession, user_id: int, payload: UserUpdate, actor_id: int | None = None
) -> User:
    """Обновить пользователя (админ)."""
    user = await db.get(User, user_id)
    if user is None:
        raise ValueError("Пользователь не найден")
    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    await db.commit()
    await db.refresh(user)
    audit("admin.user_update", user_id=actor_id, target=user.login, details=payload.model_dump(exclude_none=True))
    return user


async def ensure_admin_exists(db: AsyncSession, login: str, password: str) -> User:
    """Создать admin-пользователя при первом запуске, если БД пуста."""
    any_user = await db.scalar(select(User).limit(1))
    if any_user is not None:
        return any_user
    user = User(
        login=login,
        display_name="Administrator",
        password_hash=hash_password(password),
        role=UserRole.ADMIN.value,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    audit("system.bootstrap_admin", target=user.login)
    return user


async def ensure_admin_password(db: AsyncSession, login: str, password: str) -> None:
    """Принудительно установить пароль существующего админа по логину."""
    user = await db.scalar(select(User).where(User.login == login))
    if user is None:
        return
    user.password_hash = hash_password(password)
    await db.commit()
    audit("system.admin_password_reset", target=user.login)
