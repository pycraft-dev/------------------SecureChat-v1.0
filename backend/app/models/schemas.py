"""Pydantic-схемы (входные и выходные DTO)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RoleLiteral = Literal["admin", "worker", "constructor", "manager", "user"]
DefectStatusLiteral = Literal["new", "in_progress", "resolved", "rejected"]
SchemeApprovalLiteral = Literal["draft", "pending", "approved", "rejected"]
DailyReportStatusLiteral = Literal["draft", "submitted", "accepted"]


class LoginRequest(BaseModel):
    """Вход по логину/паролю."""

    login: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class RegisterRequest(BaseModel):
    """Регистрация нового пользователя (публичный endpoint отключён)."""

    login: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=128)


class RefreshRequest(BaseModel):
    """Обновление access-токена по refresh-токену."""

    refresh_token: str


class TokenPair(BaseModel):
    """Пара токенов access + refresh + данные пользователя."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(BaseModel):
    """Публичные данные пользователя."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    login: str
    display_name: str
    role: str
    status: str
    avatar_path: str | None = None
    is_active: bool
    last_seen_at: datetime


class UserCreate(BaseModel):
    """Создание пользователя администратором."""

    login: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=128)
    role: RoleLiteral = "worker"


class UserUpdate(BaseModel):
    """Частичное обновление пользователя админом."""

    display_name: str | None = Field(default=None, max_length=128)
    role: RoleLiteral | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)


class DesktopReleaseCreate(BaseModel):
    """Публикация релиза desktop-клиента администратором."""

    version: str = Field(min_length=1, max_length=32)
    windows_download_url: str = Field(min_length=10, max_length=1024)
    windows_sha256: str = Field(min_length=64, max_length=64)
    android_download_url: str = Field(default="", max_length=1024)
    android_sha256: str = Field(default="", max_length=64)
    notes: str = Field(default="", max_length=4000)
    is_mandatory: bool = True

    @field_validator("windows_download_url", "android_download_url")
    @classmethod
    def _validate_download_url(cls, value: str) -> str:
        url = value.strip()
        if not url:
            return ""
        if not url.startswith("https://"):
            raise ValueError("Ссылка на релиз должна начинаться с https://")
        return url

    @field_validator("windows_sha256", "android_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        digest = value.strip().lower()
        if not digest:
            return ""
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ValueError("SHA256 должен содержать 64 hex-символа")
        return digest


class DesktopReleaseOut(BaseModel):
    """Активный релиз desktop-клиента для автообновления."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    version: str
    windows_download_url: str
    windows_sha256: str
    android_download_url: str
    android_sha256: str
    notes: str
    is_mandatory: bool
    is_active: bool
    created_by: int | None
    created_at: datetime


class AndroidReleaseOut(BaseModel):
    """Активный релиз Android-клиента для проверки обновлений."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    version: str
    android_download_url: str
    android_sha256: str
    notes: str
    is_mandatory: bool
    is_active: bool
    created_by: int | None
    created_at: datetime


class MessageIn(BaseModel):
    """Отправка сообщения."""

    recipient_id: int
    text: str = Field(min_length=1, max_length=4000)
    attached_file_id: int | None = None
    reply_to_message_id: int | None = None


class MessageOut(BaseModel):
    """Сообщение для клиента (текст уже расшифрован сервером)."""

    id: int
    sender_id: int
    recipient_id: int
    text: str
    attached_file_id: int | None = None
    reply_to_message_id: int | None = None
    reply_preview: str | None = None
    created_at: datetime
    deleted_at: datetime | None = None


class FileOut(BaseModel):
    """Метаданные файла для клиента."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    uploader_id: int
    recipient_id: int | None = None
    original_name: str
    size: int
    mime: str
    created_at: datetime


class AuditEventOut(BaseModel):
    """Запись аудита для админ-панели."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    action: str
    target: str | None
    ip: str | None
    details: dict[str, Any] | None
    ts: datetime


class WSEventIn(BaseModel):
    """Событие от клиента через WebSocket."""

    type: Literal["ping", "message", "typing", "read"]
    data: dict[str, Any] = Field(default_factory=dict)


class WSEventOut(BaseModel):
    """Событие от сервера через WebSocket."""

    type: Literal["pong", "message", "typing", "read", "presence", "error"]
    data: dict[str, Any] = Field(default_factory=dict)


# ============================================================
#  Модуль "Брак"
# ============================================================


class DefectCreate(BaseModel):
    """Создание заявки по браку (обязательны description и photo)."""

    description: str = Field(min_length=1, max_length=4000)
    photo_file_id: int = Field(description="ID загруженного фото (из /files/upload)")
    workshop: str = Field(default="", max_length=128)


class DefectUpdate(BaseModel):
    """Частичное обновление заявки."""

    description: str | None = Field(default=None, max_length=4000)
    workshop: str | None = Field(default=None, max_length=128)
    status: DefectStatusLiteral | None = None
    photo_file_id: int | None = None


class DefectCommentIn(BaseModel):
    """Добавление комментария/смены статуса."""

    text: str = Field(min_length=1, max_length=2000)
    status_change: DefectStatusLiteral | None = None
    screenshot_file_id: int | None = None


class DefectCommentOut(BaseModel):
    """Комментарий заявки."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    defect_id: int
    author_id: int | None
    text: str
    status_change: str | None
    screenshot_file_id: int | None
    created_at: datetime


class DefectOut(BaseModel):
    """Заявка по браку."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    author_id: int
    author_login: str | None = None
    author_display_name: str | None = None
    workshop: str
    description: str
    status: str
    photo_file_id: int | None
    created_at: datetime
    updated_at: datetime
    comments_count: int = 0


# ============================================================
#  Модуль "Правки в схемах"
# ============================================================


class SchemeChangeCreate(BaseModel):
    """Создание заявки на правку схемы."""

    title: str = Field(min_length=2, max_length=256)
    description: str = Field(default="", max_length=4000)
    scheme_link: str | None = Field(default=None, max_length=1024)
    workshop: str = Field(default="", max_length=128)
    file_id: int | None = Field(default=None, description="ID приложенного файла схемы (PDF/PNG)")


class SchemeChangeUpdate(BaseModel):
    """Редактирование заявки."""

    title: str | None = Field(default=None, max_length=256)
    description: str | None = Field(default=None, max_length=4000)
    scheme_link: str | None = Field(default=None, max_length=1024)
    workshop: str | None = Field(default=None, max_length=128)
    approval_status: SchemeApprovalLiteral | None = None


class SchemeVersionIn(BaseModel):
    """Загрузка новой версии схемы."""

    file_id: int | None = None
    notes: str = Field(default="", max_length=2000)


class SchemeVersionOut(BaseModel):
    """Версия схемы."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    scheme_id: int
    version_number: int
    file_id: int | None
    notes: str
    uploaded_by: int | None
    created_at: datetime


class SchemeChangeOut(BaseModel):
    """Правка в схеме."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    constructor_id: int
    constructor_login: str | None = None
    title: str
    description: str
    scheme_link: str | None
    current_version: int
    current_file_id: int | None
    approval_status: str
    workshop: str
    created_at: datetime
    updated_at: datetime


# ============================================================
#  Модуль "Ежедневный отчёт"
# ============================================================


class DailyTaskItem(BaseModel):
    """Элемент чеклиста."""

    text: str = Field(min_length=1, max_length=500)
    done: bool = False


class DailyReportCreate(BaseModel):
    """Создание/обновление черновика отчёта."""

    report_date: date
    tasks: list[DailyTaskItem] = Field(default_factory=list)


class DailyReportUpdate(BaseModel):
    """Частичное обновление."""

    tasks: list[DailyTaskItem] | None = None
    status: DailyReportStatusLiteral | None = None


class DailyReportOut(BaseModel):
    """Ежедневный отчёт."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_login: str | None = None
    report_date: date
    tasks: list[DailyTaskItem] = Field(default_factory=list)
    status: str
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ============================================================
#  Экспорт
# ============================================================


class ExportRequest(BaseModel):
    """Фильтры для экспорта."""

    entity: Literal["defects", "schemes", "daily_reports"]
    format: Literal["xlsx", "pdf"] = "xlsx"
    date_from: date | None = None
    date_to: date | None = None
    status: str | None = None
    user_id: int | None = None
    workshop: str | None = None


TokenPair.model_rebuild()
