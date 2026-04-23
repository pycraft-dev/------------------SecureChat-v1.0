"""Бизнес-логика сообщений: отправка, выборка истории, удаление."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_bytes, encrypt_bytes
from app.db.models import Message
from app.models.schemas import MessageIn, MessageOut


def _to_out(message: Message, text: str, reply_preview: str | None = None) -> MessageOut:
    return MessageOut(
        id=message.id,
        sender_id=message.sender_id,
        recipient_id=message.recipient_id,
        text=text,
        attached_file_id=message.attached_file_id,
        reply_to_message_id=message.reply_to_message_id,
        reply_preview=reply_preview,
        created_at=message.created_at,
        deleted_at=message.deleted_at,
    )


def _decrypt_text(message: Message) -> str:
    try:
        return decrypt_bytes(message.nonce, message.ciphertext).decode("utf-8")
    except Exception:
        return "[ошибка расшифровки]"


async def send_message(db: AsyncSession, sender_id: int, payload: MessageIn) -> MessageOut:
    """Зашифровать и сохранить сообщение."""
    reply_preview: str | None = None
    if payload.reply_to_message_id is not None:
        replied = await db.get(Message, payload.reply_to_message_id)
        if replied is not None and replied.deleted_at is None:
            reply_preview = _decrypt_text(replied)

    blob = encrypt_bytes(payload.text.encode("utf-8"))
    message = Message(
        sender_id=sender_id,
        recipient_id=payload.recipient_id,
        nonce=blob.nonce,
        ciphertext=blob.ciphertext,
        key_id=blob.key_id,
        attached_file_id=payload.attached_file_id,
        reply_to_message_id=payload.reply_to_message_id,
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return _to_out(message, payload.text, reply_preview=reply_preview)


async def get_conversation(
    db: AsyncSession,
    user_id: int,
    peer_id: int,
    limit: int = 100,
    before_id: int | None = None,
) -> list[MessageOut]:
    """История переписки user_id ↔ peer_id (сортировка от новых к старым, потом разворачиваем)."""
    stmt = select(Message).where(
        or_(
            and_(Message.sender_id == user_id, Message.recipient_id == peer_id),
            and_(Message.sender_id == peer_id, Message.recipient_id == user_id),
        ),
        Message.deleted_at.is_(None),
    )
    if before_id is not None:
        stmt = stmt.where(Message.id < before_id)
    stmt = stmt.order_by(Message.id.desc()).limit(min(limit, 500))
    rows = (await db.execute(stmt)).scalars().all()
    reply_ids = {
        int(row.reply_to_message_id)
        for row in rows
        if row.reply_to_message_id is not None
    }
    reply_texts: dict[int, str] = {}
    if reply_ids:
        reply_rows = (await db.execute(select(Message).where(Message.id.in_(reply_ids)))).scalars().all()
        reply_texts = {int(row.id): _decrypt_text(row) for row in reply_rows}

    out: list[MessageOut] = []
    for row in rows:
        text = _decrypt_text(row)
        preview = None
        if row.reply_to_message_id is not None:
            preview = reply_texts.get(int(row.reply_to_message_id))
        out.append(_to_out(row, text, reply_preview=preview))
    out.reverse()
    return out


async def soft_delete(db: AsyncSession, message_id: int, user_id: int) -> bool:
    """Мягко удалить сообщение (только автор)."""
    message = await db.get(Message, message_id)
    if message is None or message.sender_id != user_id or message.deleted_at is not None:
        return False
    message.deleted_at = datetime.now(tz=timezone.utc)
    await db.commit()
    return True
