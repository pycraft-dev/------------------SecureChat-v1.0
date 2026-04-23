"""REST-роутер авторизации: /auth/login, /auth/refresh, /auth/logout.

Публичная регистрация отключена в MVP v2.0 — создание пользователей
выполняется только администратором через ``POST /admin/users``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
from app.models.schemas import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
)
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    status_code=status.HTTP_403_FORBIDDEN,
    include_in_schema=True,
    responses={403: {"description": "Публичная регистрация отключена"}},
)
async def register_disabled(_payload: RegisterRequest) -> Response:
    """Публичная регистрация запрещена.

    Используйте ``POST /admin/users`` (требуется admin-токен). Данный маршрут
    сохранён осознанно и всегда отвечает 403, чтобы старые клиенты получали
    понятную ошибку.
    """
    raise HTTPException(
        status.HTTP_403_FORBIDDEN,
        "Публичная регистрация отключена. Обратитесь к администратору.",
    )


@router.post("/login", response_model=TokenPair)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> TokenPair:
    """Вход по логину/паролю. Возвращает пару access + refresh токенов."""
    try:
        user = await auth_service.authenticate(db, payload)
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return await auth_service.issue_tokens(
        db,
        user,
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_session),
) -> TokenPair:
    """Обновить пару токенов по refresh-токену."""
    try:
        return await auth_service.refresh_tokens(db, payload.refresh_token)
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
)
async def logout(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Отозвать текущий refresh-токен."""
    await auth_service.logout(db, payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
