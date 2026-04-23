"""Локальный SQLite-кэш переписки для офлайн-доступа к истории."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from pathlib import Path

from src.utils.paths import app_data_dir

_logger = logging.getLogger(__name__)


class MessageCache:
    """SQLite-кэш сообщений (по паре собеседников)."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (app_data_dir() / "cache.sqlite3")
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    peer_id INTEGER NOT NULL,
                    sender_id INTEGER NOT NULL,
                    recipient_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    attached_file_id INTEGER,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_pair
                    ON messages(user_id, peer_id, created_at);
                """
            )

    def _pair_key(self, user_id: int, peer_id: int) -> tuple[int, int]:
        return (user_id, peer_id)

    def replace_conversation(self, user_id: int, peer_id: int, messages: list[dict]) -> None:
        """Полностью заменить сохранённую переписку user↔peer."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM messages WHERE user_id=? AND peer_id=?",
                self._pair_key(user_id, peer_id),
            )
            conn.executemany(
                """
                INSERT OR REPLACE INTO messages
                    (id, user_id, peer_id, sender_id, recipient_id, text,
                     attached_file_id, created_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [_row(user_id, peer_id, m) for m in messages],
            )

    def append_message(self, user_id: int, peer_id: int, message: dict) -> None:
        """Добавить одно сообщение в кэш."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO messages
                    (id, user_id, peer_id, sender_id, recipient_id, text,
                     attached_file_id, created_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                _row(user_id, peer_id, message),
            )

    def load_conversation(self, user_id: int, peer_id: int, limit: int = 200) -> list[dict]:
        """Загрузить кэшированную переписку (по возрастанию времени)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload FROM messages
                WHERE user_id=? AND peer_id=?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (user_id, peer_id, limit),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def clear(self) -> None:
        """Очистить весь кэш."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages")


def _row(user_id: int, peer_id: int, message: dict) -> tuple:
    return (
        int(message.get("id", 0) or 0),
        user_id,
        peer_id,
        int(message.get("sender_id", 0) or 0),
        int(message.get("recipient_id", 0) or 0),
        message.get("text", ""),
        message.get("attached_file_id"),
        str(message.get("created_at", "")),
        json.dumps(message, ensure_ascii=False),
    )
