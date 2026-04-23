"""Точка входа FastAPI-приложения SecureChat."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import (
    admin,
    auth,
    daily_reports,
    defects,
    export,
    files,
    messages,
    schematics,
    updates,
    users,
    ws,
)
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.base import Base, SessionLocal, engine
from app.services.user_service import ensure_admin_exists

_logger = logging.getLogger("securechat")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Инициализация при старте и корректное завершение."""
    setup_logging()
    settings = get_settings()
    _logger.info("Starting %s v%s", settings.app_name, settings.app_version)

    async with engine.begin() as conn:
        try:
            await conn.execute(text("SELECT 1"))
        except Exception as exc:
            _logger.warning("Не удалось подключиться к БД при старте: %s", exc)
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_messages_reply_column)

    async with SessionLocal() as db:
        try:
            await ensure_admin_exists(db, login="admin", password="pass123")
        except Exception as exc:
            _logger.warning("bootstrap admin не создан: %s", exc)

    if settings.demo_seed_on_startup:
        try:
            from app.services.demo_seed import seed as _seed_demo

            await _seed_demo(reset=False)
            _logger.info("demo seed выполнен")
        except Exception as exc:  # noqa: BLE001
            _logger.warning("demo seed пропущен: %s", exc)

    yield

    _logger.info("Shutting down %s", settings.app_name)
    await engine.dispose()


def create_app() -> FastAPI:
    """Собрать FastAPI-приложение."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Корпоративный чат SecureChat — REST + WebSocket API.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(messages.router)
    app.include_router(files.router)
    app.include_router(admin.router)
    app.include_router(ws.router)
    app.include_router(defects.router)
    app.include_router(schematics.router)
    app.include_router(daily_reports.router)
    app.include_router(export.router)
    app.include_router(updates.router)

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        """Проверка живости сервера."""
        return {"status": "ok", "version": settings.app_version}

    return app


app = create_app()


def _ensure_messages_reply_column(sync_conn) -> None:
    """Совместимость схемы: добавить reply_to_message_id при отсутствии."""
    from sqlalchemy import inspect

    try:
        inspector = inspect(sync_conn)
        cols = {c["name"] for c in inspector.get_columns("messages")}
        if "reply_to_message_id" in cols:
            return
        sync_conn.execute(text("ALTER TABLE messages ADD COLUMN reply_to_message_id BIGINT NULL"))
        _logger.info("Schema patch: added messages.reply_to_message_id")
    except Exception as exc:  # noqa: BLE001
        _logger.warning("Schema patch skipped for messages.reply_to_message_id: %s", exc)


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
