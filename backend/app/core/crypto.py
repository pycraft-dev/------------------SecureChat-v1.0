"""Серверное AES-256-GCM шифрование сообщений и файлов."""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

NONCE_SIZE = 12
_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class EncryptedBlob:
    """Результат шифрования: nonce + ciphertext + идентификатор ключа."""

    nonce: bytes
    ciphertext: bytes
    key_id: str


def _load_key() -> bytes:
    """Загрузить AES-ключ из настроек (base64-строка, 32 байта)."""
    settings = get_settings()
    raw = settings.aes_key_base64.strip()
    if not raw:
        raise RuntimeError(
            "AES_KEY_BASE64 не задан. Сгенерируйте 32 байта: "
            "python -c \"import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())\""
        )
    try:
        key = base64.urlsafe_b64decode(raw)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("AES_KEY_BASE64 должен быть валидным base64") from exc
    if len(key) != 32:
        raise RuntimeError("AES_KEY_BASE64 должен декодироваться в ровно 32 байта")
    return key


def _aesgcm() -> AESGCM:
    """Построить AESGCM-объект на текущем ключе."""
    return AESGCM(_load_key())


def encrypt_bytes(data: bytes, associated: bytes | None = None) -> EncryptedBlob:
    """Зашифровать произвольные байты (сообщение, небольшой файл)."""
    nonce = os.urandom(NONCE_SIZE)
    ciphertext = _aesgcm().encrypt(nonce, data, associated)
    return EncryptedBlob(nonce=nonce, ciphertext=ciphertext, key_id=get_settings().aes_key_id)


def decrypt_bytes(nonce: bytes, ciphertext: bytes, associated: bytes | None = None) -> bytes:
    """Расшифровать ранее зашифрованные байты."""
    return _aesgcm().decrypt(nonce, ciphertext, associated)


def encrypt_file(source: Path, destination: Path) -> EncryptedBlob:
    """Зашифровать файл целиком (читается в память; для v1.0 лимит 100 МБ).

    Для v2.0 планируется чанковое шифрование больших файлов.
    """
    data = source.read_bytes()
    blob = encrypt_bytes(data)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(blob.nonce + blob.ciphertext)
    return blob


def decrypt_file_to_bytes(encrypted_path: Path) -> bytes:
    """Прочитать зашифрованный файл и вернуть расшифрованные байты."""
    raw = encrypted_path.read_bytes()
    if len(raw) < NONCE_SIZE + 16:
        raise ValueError("Повреждённый зашифрованный файл (слишком короткий)")
    nonce, ciphertext = raw[:NONCE_SIZE], raw[NONCE_SIZE:]
    return decrypt_bytes(nonce, ciphertext)


def generate_new_key_base64() -> str:
    """Утилита: сгенерировать новый AES-256 ключ в base64-представлении."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
