"""REST-роутер файлов: /files/upload, /files/download/{id}."""
from __future__ import annotations

import urllib.parse
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.base import get_session
from app.db.models import User
from app.models.schemas import FileOut
from app.services import file_service
from app.services.file_service import FileTooLargeError

router = APIRouter(prefix="/files", tags=["files"])


@router.post("/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    upload: UploadFile = File(...),
    recipient_id: int | None = Form(default=None),
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> FileOut:
    """Загрузить файл (будет зашифрован на сервере)."""
    settings = get_settings()
    data = await upload.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Файл больше {settings.max_upload_mb} МБ",
        )
    try:
        record = await file_service.save_encrypted_file(
            db,
            uploader_id=current.id,
            recipient_id=recipient_id,
            original_name=upload.filename or "file.bin",
            mime=upload.content_type or "application/octet-stream",
            data=data,
        )
    except FileTooLargeError as exc:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(exc)) from exc
    return FileOut.model_validate(record)


@router.get("/download/{file_id}")
async def download_file(
    file_id: int,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Скачать файл (сервер расшифровывает перед отдачей)."""
    try:
        record, data = await file_service.read_decrypted_file(db, file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    filename_quoted = urllib.parse.quote(record.original_name)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename_quoted}",
    }
    return Response(content=data, media_type=record.mime, headers=headers)


@router.get("/{file_id}", response_model=FileOut)
async def file_info(
    file_id: int,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> FileOut:
    """Получить метаданные файла."""
    record, _data = await file_service.read_decrypted_file(db, file_id)
    return FileOut.model_validate(record)
