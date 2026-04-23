"""WebSocket-клиент mobile (поверх websocket-client)."""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable

import websocket

_logger = logging.getLogger(__name__)


class WebSocketClient:
    """Фоновый WebSocket с авто-переподключением."""

    def __init__(
        self,
        base_url: str,
        access_token: str | None,
        on_event: Callable[[dict[str, Any]], None],
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._access_token = access_token
        self._on_event = on_event
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None
        self._ws: websocket.WebSocketApp | None = None

    def start(self) -> None:
        """Запустить подключение в фоне."""
        if self._thread and self._thread.is_alive():
            return
        self._stopped.clear()
        self._thread = threading.Thread(target=self._run, name="ws-mobile", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Остановить."""
        self._stopped.set()
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass

    def send(self, event: dict[str, Any]) -> None:
        """Отправить событие."""
        if self._ws is None:
            return
        try:
            self._ws.send(json.dumps(event))
        except Exception as exc:
            _logger.warning("ws send error: %s", exc)

    def _ws_url(self) -> str:
        scheme = "wss" if self._base_url.startswith("https") else "ws"
        host = self._base_url.split("://", 1)[-1]
        return f"{scheme}://{host}/ws?token={self._access_token or ''}"

    def _run(self) -> None:
        backoff = 1.0
        while not self._stopped.is_set():
            try:
                self._ws = websocket.WebSocketApp(
                    self._ws_url(),
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )
                self._ws.run_forever(ping_interval=30, ping_timeout=15)
            except Exception as exc:
                _logger.warning("ws error: %s", exc)
            if self._stopped.is_set():
                break
            time.sleep(min(backoff, 30))
            backoff *= 2

    def _on_message(self, _ws: Any, raw: str) -> None:
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            return
        try:
            self._on_event(event)
        except Exception as exc:
            _logger.error("ws callback error: %s", exc)

    def _on_error(self, _ws: Any, error: Any) -> None:
        _logger.warning("ws error: %s", error)

    def _on_close(self, _ws: Any, _status: Any, _msg: Any) -> None:
        _logger.info("ws closed")
