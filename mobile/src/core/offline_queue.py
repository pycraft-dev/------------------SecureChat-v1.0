"""Локальная offline-очередь для модулей "Брак" и "Ежедневный отчёт".

Используется в mobile-клиенте: пользователь может сохранить заявку или отчёт
на устройстве без доступа к сети, а при появлении соединения фоновый синк
отправит накопленные записи на сервер.

Хранение — SQLite рядом с основным кэшем чата.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.utils.paths import app_data_dir

_logger = logging.getLogger(__name__)


@dataclass
class QueueItem:
    """Элемент очереди отправки."""

    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int
    last_error: str | None
    created_at: float


class OfflineQueue:
    """Файловая очередь задач синхронизации."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (app_data_dir() / "offline_queue.sqlite3")
        self._lock = threading.Lock()
        self._init()
        self._sync_thread: threading.Thread | None = None
        self._stopped = threading.Event()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._lock, self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_queue_kind_attempts ON queue(kind, attempts);
                """
            )

    def enqueue(self, kind: str, payload: dict[str, Any]) -> int:
        """Поставить задачу. Возвращает id записи."""
        with self._lock, self._conn() as c:
            cur = c.execute(
                "INSERT INTO queue (kind, payload, attempts, created_at) VALUES (?, ?, 0, ?)",
                (kind, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            return int(cur.lastrowid or 0)

    def pending(self, limit: int = 50) -> list[QueueItem]:
        """Получить ожидающие отправки элементы."""
        with self._lock, self._conn() as c:
            rows = c.execute(
                "SELECT id, kind, payload, attempts, last_error, created_at "
                "FROM queue ORDER BY created_at ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            QueueItem(
                id=int(r["id"]),
                kind=str(r["kind"]),
                payload=json.loads(r["payload"]),
                attempts=int(r["attempts"]),
                last_error=r["last_error"],
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]

    def count(self) -> int:
        """Число ожидающих записей."""
        with self._lock, self._conn() as c:
            row = c.execute("SELECT COUNT(*) AS n FROM queue").fetchone()
        return int(row["n"]) if row else 0

    def remove(self, item_id: int) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM queue WHERE id=?", (item_id,))

    def mark_failed(self, item_id: int, error: str) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "UPDATE queue SET attempts=attempts+1, last_error=? WHERE id=?",
                (error[:500], item_id),
            )

    def start_sync_loop(
        self,
        *,
        sync_fn: Callable[[QueueItem], bool],
        interval: float = 30.0,
    ) -> None:
        """Запустить фоновую попытку синхронизации каждые ``interval`` секунд.

        ``sync_fn`` должна вернуть True при успехе (запись удаляется) или False
        при ошибке (счётчик attempts инкрементируется).
        """
        if self._sync_thread and self._sync_thread.is_alive():
            return
        self._stopped.clear()

        def loop() -> None:
            while not self._stopped.wait(interval):
                try:
                    items = self.pending(limit=10)
                    for item in items:
                        try:
                            ok = sync_fn(item)
                        except Exception as exc:  # noqa: BLE001
                            _logger.warning("sync failed: %s", exc)
                            self.mark_failed(item.id, str(exc))
                            continue
                        if ok:
                            self.remove(item.id)
                        else:
                            self.mark_failed(item.id, "sync_returned_false")
                except Exception as exc:  # noqa: BLE001
                    _logger.warning("queue loop error: %s", exc)

        thread = threading.Thread(target=loop, daemon=True, name="offline-queue")
        thread.start()
        self._sync_thread = thread

    def stop(self) -> None:
        """Остановить фоновую синхронизацию."""
        self._stopped.set()


_shared: OfflineQueue | None = None


def get_queue() -> OfflineQueue:
    """Singleton-очередь (инициализируется один раз на процесс)."""
    global _shared
    if _shared is None:
        _shared = OfflineQueue()
    return _shared
