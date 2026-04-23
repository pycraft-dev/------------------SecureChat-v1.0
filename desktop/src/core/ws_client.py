"""WebSocket-клиент SecureChat с авто-переподключением."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any, Callable

import websockets
from websockets.exceptions import ConnectionClosed

_logger = logging.getLogger(__name__)


class WebSocketClient:
    """Синхронный фасад над асинхронным websockets-клиентом.

    Запускает фоновый поток с asyncio-циклом, автоматически переподключается,
    шлёт heartbeat ping каждые 30 секунд.
    """

    def __init__(
        self,
        base_url: str,
        access_token: str | None,
        on_event: Callable[[dict[str, Any]], None],
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._access_token = access_token
        self._on_event = on_event
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stopped = threading.Event()
        self._ws: Any = None

    def start(self) -> None:
        """Запустить клиент в фоновом потоке."""
        if self._thread and self._thread.is_alive():
            return
        self._stopped.clear()
        self._thread = threading.Thread(target=self._run, name="ws-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Остановить клиент."""
        self._stopped.set()
        if self._loop:
            if self._ws is not None:
                asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)

    def send(self, event: dict[str, Any]) -> None:
        """Отправить событие на сервер (потокобезопасно)."""
        if not self._loop or not self._ws:
            return
        asyncio.run_coroutine_threadsafe(self._safe_send(event), self._loop)

    async def _safe_send(self, event: dict[str, Any]) -> None:
        try:
            await self._ws.send(json.dumps(event))
        except Exception as exc:
            _logger.warning("ws send failed: %s", exc)

    def _run(self) -> None:
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._main())
        except Exception as exc:
            _logger.exception("ws thread crashed: %s", exc)
        finally:
            if self._loop is not None and not self._loop.is_closed():
                self._loop.close()

    def _ws_url(self) -> str:
        scheme = "wss" if self._base_url.startswith("https") else "ws"
        host = self._base_url.split("://", 1)[-1]
        token = self._access_token or ""
        return f"{scheme}://{host}/ws?token={token}"

    async def _main(self) -> None:
        backoff = 1.0
        while not self._stopped.is_set():
            try:
                async with websockets.connect(
                    self._ws_url(), ping_interval=30, ping_timeout=15
                ) as ws:
                    self._ws = ws
                    backoff = 1.0
                    _logger.info("ws: connected")
                    await self._read_loop(ws)
            except ConnectionClosed as exc:
                _logger.info("ws: closed (%s)", exc)
            except Exception as exc:
                _logger.warning("ws: connect error: %s", exc)
            finally:
                self._ws = None
            if self._stopped.is_set():
                break
            await asyncio.sleep(min(backoff, 30))
            backoff *= 2

    async def _read_loop(self, ws: Any) -> None:
        async for raw in ws:
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            try:
                self._on_event(event)
            except Exception as exc:
                _logger.error("ws callback error: %s", exc)
