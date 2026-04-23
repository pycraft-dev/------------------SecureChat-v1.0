"""Настройки приложения через pydantic-settings (.env)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
ROOT_DIR: Path = BASE_DIR.parent


class Settings(BaseSettings):
    """Конфигурация сервера SecureChat.

    Все значения читаются из переменных окружения и файла .env.
    Для продакшена обязательно переопределите AES_KEY_BASE64 и JWT_SECRET.
    """

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "SecureChat"
    app_version: str = "2.0.0"
    debug: bool = False
    log_level: str = "INFO"

    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "*"

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_user: str = "securechat"
    postgres_password: str = "change_me"
    postgres_db: str = "securechat"
    database_url: str | None = None

    aes_key_base64: str = Field(default="", description="32 байта AES-ключа (base64)")
    aes_key_id: str = "v1"

    jwt_secret: str = Field(default="change_me_jwt_secret")
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_min: int = 30
    jwt_refresh_ttl_days: int = 14

    max_upload_mb: int = 100
    upload_dir: str = "uploads"

    default_language: str = "ru"

    notify_enabled: bool = False

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    notify_email_to: str = ""

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    demo_seed_on_startup: bool = False

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @property
    def cors_origins_list(self) -> list[str]:
        """Список CORS origins. '*' означает разрешить всё."""
        if not self.cors_origins or self.cors_origins.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def db_dsn(self) -> str:
        """Строка подключения к PostgreSQL (async)."""
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def max_upload_bytes(self) -> int:
        """Лимит загружаемого файла в байтах."""
        return self.max_upload_mb * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        """Абсолютный путь к папке загрузок."""
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BASE_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def logs_path(self) -> Path:
        """Абсолютный путь к папке логов."""
        path = BASE_DIR / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton-доступ к настройкам."""
    return Settings()
