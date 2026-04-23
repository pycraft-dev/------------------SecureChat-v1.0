"""ORM-модели SecureChat: пользователи, сообщения, файлы, сессии, аудит."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

# JSONB для Postgres и обычный JSON для остальных диалектов (например, SQLite
# используется для быстрого демо). В рантайме колонка ведёт себя одинаково.
JsonDictType = JSON().with_variant(JSONB(), "postgresql")

# В SQLite автоинкремент работает только для INTEGER PRIMARY KEY (ROWID alias),
# поэтому BigInteger-PK переключаем на Integer для sqlite. На Postgres остаётся
# BIGINT, совместимость полей с FK сохраняется.
BigIntPk = BigInteger().with_variant(Integer(), "sqlite")

from app.db.base import Base


class UserRole(StrEnum):
    """Роли пользователей.

    `admin`       — полный доступ, управление пользователями и экспорт.
    `worker`      — создаёт заявки по браку и ежедневные отчёты.
    `constructor` — правки в схемах и просмотр брака по своим участкам.
    `manager`     — устаревшая роль (оставлена для совместимости).
    `user`        — устаревшая роль (оставлена для совместимости).
    """

    ADMIN = "admin"
    WORKER = "worker"
    CONSTRUCTOR = "constructor"
    MANAGER = "manager"
    USER = "user"


class UserStatus(StrEnum):
    """Статусы пользователя."""

    ONLINE = "online"
    OFFLINE = "offline"
    DND = "dnd"


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


class User(Base):
    """Пользователь системы."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), default=UserRole.USER.value, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=UserStatus.OFFLINE.value, nullable=False)
    avatar_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    sent_messages: Mapped[list["Message"]] = relationship(
        "Message",
        foreign_keys="Message.sender_id",
        back_populates="sender",
        cascade="all, delete-orphan",
    )


class Message(Base):
    """Текстовое сообщение (личный чат)."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_id: Mapped[str] = mapped_column(String(16), nullable=False, default="v1")
    attached_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    reply_to_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sender: Mapped[User] = relationship("User", foreign_keys=[sender_id], back_populates="sent_messages")
    recipient: Mapped[User] = relationship("User", foreign_keys=[recipient_id])

    __table_args__ = (
        Index("ix_messages_sender_recipient_created", "sender_id", "recipient_id", "created_at"),
        Index("ix_messages_recipient_created", "recipient_id", "created_at"),
    )


class File(Base):
    """Метаданные зашифрованного файла."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    uploader_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    original_name: Mapped[str] = mapped_column(String(512), nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime: Mapped[str] = mapped_column(String(128), nullable=False, default="application/octet-stream")
    stored_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    key_id: Mapped[str] = mapped_column(String(16), nullable=False, default="v1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Session(Base):
    """Активная сессия (refresh-токен)."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    """Событие аудита (кроме лог-файла также пишем в БД для удобной выборки админом)."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str | None] = mapped_column(String(256), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict | None] = mapped_column(JsonDictType, nullable=True)
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_audit_events_ts", "ts"),)


class DesktopRelease(Base):
    """Опубликованный релиз desktop-клиента для автообновления."""

    __tablename__ = "desktop_releases"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    windows_download_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    windows_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    android_download_url: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    android_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_desktop_releases_active_created", "is_active", "created_at"),
    )
