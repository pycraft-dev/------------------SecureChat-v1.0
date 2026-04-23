"""Бизнес-логика файлов: шифрованная загрузка и скачивание."""
from __future__ import annotations

import logging
import secrets
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import decrypt_file_to_bytes, encrypt_file
from app.db.models import File

_logger = logging.getLogger(__name__)


class FileTooLargeError(Exception):
    """Превышен лимит размера файла."""


async def save_encrypted_file(
    db: AsyncSession,
    *,
    uploader_id: int,
    recipient_id: int | None,
    original_name: str,
    mime: str,
    data: bytes,
) -> File:
    """Зашифровать и сохранить файл, создать запись в БД."""
    settings = get_settings()
    size = len(data)
    if size > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"Файл больше лимита {settings.max_upload_mb} МБ "
            f"(получено {size / 1024 / 1024:.1f} МБ)"
        )

    upload_dir: Path = settings.upload_path
    unique = secrets.token_urlsafe(24)
    stored = upload_dir / f"{unique}.enc"

    tmp_plain = upload_dir / f"{unique}.plain.tmp"
    try:
        tmp_plain.write_bytes(data)
        encrypt_file(tmp_plain, stored)
    finally:
        if tmp_plain.exists():
            tmp_plain.unlink(missing_ok=True)

    record = File(
        uploader_id=uploader_id,
        recipient_id=recipient_id,
        original_name=original_name,
        size=size,
        mime=mime or "application/octet-stream",
        stored_path=str(stored.name),
        key_id=settings.aes_key_id,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def read_decrypted_file(db: AsyncSession, file_id: int) -> tuple[File, bytes]:
    """Получить файл и вернуть расшифрованное содержимое."""
    record = await db.get(File, file_id)
    if record is None:
        raise FileNotFoundError("Файл не найден")
    settings = get_settings()
    path = settings.upload_path / record.stored_path
    if not path.exists():
        raise FileNotFoundError("Зашифрованный файл отсутствует на диске")
    data = decrypt_file_to_bytes(path)
    return record, data
