"""Реестр WebSocket-подключений (presence + маршрутизация сообщений)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import WebSocket

_logger = logging.getLogger(__name__)


class ConnectionHub:
    """Хранит активные WebSocket-подключения пользователей."""

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, user_id: int, ws: WebSocket) -> None:
        """Зарегистрировать новое подключение пользователя."""
        async with self._lock:
            self._connections.setdefault(user_id, set()).add(ws)
        _logger.info("ws: user %s connected (total=%s)", user_id, self.connection_count(user_id))

    async def disconnect(self, user_id: int, ws: WebSocket) -> None:
        """Удалить подключение."""
        async with self._lock:
            sockets = self._connections.get(user_id)
            if sockets and ws in sockets:
                sockets.discard(ws)
                if not sockets:
                    self._connections.pop(user_id, None)
        _logger.info("ws: user %s disconnected", user_id)

    def is_online(self, user_id: int) -> bool:
        """True, если у пользователя есть активные сокеты."""
        return bool(self._connections.get(user_id))

    def connection_count(self, user_id: int) -> int:
        """Сколько активных сокетов у пользователя."""
        return len(self._connections.get(user_id, ()))

    async def send_to_user(self, user_id: int, payload: dict[str, Any]) -> int:
        """Отправить JSON всем сокетам пользователя. Возвращает число успешных отправок."""
        sockets = list(self._connections.get(user_id, ()))
        ok = 0
        for socket in sockets:
            try:
                await socket.send_json(payload)
                ok += 1
            except Exception as exc:
                _logger.warning("ws: send failed to user %s: %s", user_id, exc)
                await self.disconnect(user_id, socket)
        return ok

    async def broadcast(self, payload: dict[str, Any], *, exclude_user_id: int | None = None) -> int:
        """Разослать событие всем онлайн-пользователям."""
        recipients = list(self._connections.keys())
        sent = 0
        for user_id in recipients:
            if exclude_user_id is not None and user_id == exclude_user_id:
                continue
            sent += await self.send_to_user(user_id, payload)
        return sent


hub = ConnectionHub()
