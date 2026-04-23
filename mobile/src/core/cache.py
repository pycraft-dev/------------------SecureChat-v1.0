"""SQLite-кэш переписки для офлайн-доступа (mobile)."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from src.utils.paths import app_data_dir


class MessageCache:
    """Простой SQLite-кэш сообщений."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (app_data_dir() / "cache.sqlite3")
        self._lock = threading.Lock()
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._lock, self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    peer_id INTEGER NOT NULL,
                    sender_id INTEGER NOT NULL DEFAULT 0,
                    recipient_id INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(user_id, peer_id, created_at);
                """
            )
            self._ensure_schema(c)

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        """Поддержать миграцию старых локальных схем кэша без потери данных."""
        rows = conn.execute("PRAGMA table_info(messages)").fetchall()
        columns = {str(r[1]) for r in rows}
        required = {"id", "user_id", "peer_id", "sender_id", "recipient_id", "created_at", "payload"}
        if required.issubset(columns):
            return

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages_v2 (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL DEFAULT 0,
                recipient_id INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            """
        )
        existing_cols = [name for name in ("id", "user_id", "peer_id", "created_at", "payload") if name in columns]
        if existing_cols:
            cols_csv = ", ".join(existing_cols)
            conn.execute(
                f"INSERT OR REPLACE INTO messages_v2 ({cols_csv}) SELECT {cols_csv} FROM messages"
            )
        conn.executescript(
            """
            DROP TABLE IF EXISTS messages;
            ALTER TABLE messages_v2 RENAME TO messages;
            CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(user_id, peer_id, created_at);
            """
        )

    def replace_conversation(self, user_id: int, peer_id: int, messages: list[dict]) -> None:
        """Перезаписать переписку."""
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM messages WHERE user_id=? AND peer_id=?", (user_id, peer_id))
            c.executemany(
                "INSERT OR REPLACE INTO messages (id, user_id, peer_id, sender_id, recipient_id, created_at, payload) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        int(m.get("id", 0) or 0),
                        user_id,
                        peer_id,
                        int(m.get("sender_id", 0) or 0),
                        int(m.get("recipient_id", 0) or 0),
                        str(m.get("created_at", "")),
                        json.dumps(m, ensure_ascii=False),
                    )
                    for m in messages
                ],
            )

    def append(self, user_id: int, peer_id: int, message: dict) -> None:
        """Добавить одно сообщение."""
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO messages (id, user_id, peer_id, sender_id, recipient_id, created_at, payload) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    int(message.get("id", 0) or 0),
                    user_id,
                    peer_id,
                    int(message.get("sender_id", 0) or 0),
                    int(message.get("recipient_id", 0) or 0),
                    str(message.get("created_at", "")),
                    json.dumps(message, ensure_ascii=False),
                ),
            )

    def load(self, user_id: int, peer_id: int, limit: int = 200) -> list[dict]:
        """Загрузить историю из кэша."""
        with self._lock, self._conn() as c:
            rows = c.execute(
                "SELECT payload FROM messages WHERE user_id=? AND peer_id=? ORDER BY created_at ASC LIMIT ?",
                (user_id, peer_id, limit),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def latest_by_peer(self, user_id: int) -> dict[int, dict]:
        """Последнее сообщение по каждому peer для chat list."""
        with self._lock, self._conn() as c:
            rows = c.execute(
                "SELECT peer_id, payload FROM messages WHERE user_id=? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        out: dict[int, dict] = {}
        for row in rows:
            peer_id = int(row["peer_id"])
            if peer_id not in out:
                out[peer_id] = json.loads(row["payload"])
        return out
