"""Безопасность: bcrypt-пароли и JWT (access + refresh)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_logger = logging.getLogger(__name__)

TokenType = Literal["access", "refresh"]


def hash_password(password: str) -> str:
    """Получить bcrypt-хеш пароля."""
    return _pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Сравнить пароль с bcrypt-хешем."""
    try:
        return _pwd_context.verify(plain, hashed)
    except (ValueError, TypeError) as exc:
        _logger.warning("Ошибка проверки пароля: %s", exc)
        return False


def create_token(
    subject: str | int,
    token_type: TokenType = "access",
    extra: dict[str, Any] | None = None,
) -> str:
    """Создать JWT-токен указанного типа."""
    settings = get_settings()
    now = datetime.now(tz=timezone.utc)
    if token_type == "access":
        exp = now + timedelta(minutes=settings.jwt_access_ttl_min)
    else:
        exp = now + timedelta(days=settings.jwt_refresh_ttl_days)

    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    """Декодировать и проверить JWT. Возвращает payload или выбрасывает JWTError."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        _logger.info("JWT decode failed: %s", exc)
        raise
