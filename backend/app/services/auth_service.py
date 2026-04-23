"""Бизнес-логика авторизации: регистрация, вход, refresh, выход."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import audit
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.db.models import Session as SessionModel
from app.db.models import User, UserRole, UserStatus
from app.models.schemas import LoginRequest, RegisterRequest, TokenPair, UserOut

_logger = logging.getLogger(__name__)


class AuthError(Exception):
    """Ошибка аутентификации/авторизации."""


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    """Зарегистрировать пользователя (если логин свободен)."""
    existing = await db.scalar(select(User).where(User.login == payload.login))
    if existing is not None:
        raise AuthError("Логин уже занят")

    user = User(
        login=payload.login,
        display_name=payload.display_name or payload.login,
        password_hash=hash_password(payload.password),
        role=UserRole.USER.value,
        status=UserStatus.OFFLINE.value,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    audit("user.register", user_id=user.id, target=user.login)
    return user


async def authenticate(db: AsyncSession, payload: LoginRequest) -> User:
    """Проверить логин/пароль и вернуть пользователя."""
    user = await db.scalar(select(User).where(User.login == payload.login))
    if user is None or not user.is_active:
        raise AuthError("Неверный логин или пароль")
    if not verify_password(payload.password, user.password_hash):
        audit("user.login_failed", target=payload.login)
        raise AuthError("Неверный логин или пароль")
    user.last_seen_at = datetime.now(tz=timezone.utc)
    user.status = UserStatus.ONLINE.value
    await db.commit()
    return user


async def issue_tokens(
    db: AsyncSession,
    user: User,
    *,
    user_agent: str | None = None,
    ip: str | None = None,
) -> TokenPair:
    """Выпустить access + refresh токены и сохранить сессию."""
    settings = get_settings()
    access = create_token(user.id, "access", extra={"role": user.role, "login": user.login})
    refresh = create_token(user.id, "refresh")
    session = SessionModel(
        user_id=user.id,
        refresh_token_hash=_hash_refresh(refresh),
        user_agent=user_agent,
        ip=ip,
        expires_at=datetime.now(tz=timezone.utc) + timedelta(days=settings.jwt_refresh_ttl_days),
    )
    db.add(session)
    await db.commit()
    audit("user.login", user_id=user.id, target=user.login, ip=ip)
    return TokenPair(access_token=access, refresh_token=refresh, user=UserOut.model_validate(user))


async def refresh_tokens(db: AsyncSession, refresh_token: str) -> TokenPair:
    """Обновить пару токенов по refresh-токену."""
    try:
        payload = decode_token(refresh_token)
    except Exception as exc:
        raise AuthError("Неверный refresh-токен") from exc
    if payload.get("type") != "refresh":
        raise AuthError("Ожидался refresh-токен")

    user_id = int(payload["sub"])
    token_hash = _hash_refresh(refresh_token)
    session = await db.scalar(
        select(SessionModel).where(
            SessionModel.refresh_token_hash == token_hash,
            SessionModel.revoked_at.is_(None),
        )
    )
    now = datetime.now(tz=timezone.utc)
    expires_at = session.expires_at if session is not None else None
    if expires_at is not None and expires_at.tzinfo is None:
        # SQLite возвращает datetime без timezone — считаем, что это UTC.
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if session is None or expires_at is None or expires_at < now:
        raise AuthError("Сессия не найдена или истекла")

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthError("Пользователь заблокирован")

    session.revoked_at = datetime.now(tz=timezone.utc)
    await db.flush()
    return await issue_tokens(db, user)


async def logout(db: AsyncSession, refresh_token: str) -> None:
    """Отозвать refresh-токен."""
    token_hash = _hash_refresh(refresh_token)
    session = await db.scalar(
        select(SessionModel).where(SessionModel.refresh_token_hash == token_hash)
    )
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(tz=timezone.utc)
        await db.commit()
        audit("user.logout", user_id=session.user_id)
