"""Сохранение/загрузка локальных настроек desktop-клиента (JSON в AppData)."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from src.utils.paths import app_data_dir

_logger = logging.getLogger(__name__)


@dataclass
class AppSettings:
    """Пользовательские настройки приложения."""

    server_url: str = "https://your-server.ru"
    last_login: str = ""
    theme: str = "dark"
    language: str = "ru"
    autostart: bool = False
    refresh_token: str = ""

    @classmethod
    def load(cls) -> "AppSettings":
        """Загрузить настройки из файла или вернуть значения по умолчанию."""
        path = cls.path()
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            base = cls()
            for key, value in raw.items():
                if hasattr(base, key):
                    setattr(base, key, value)
            return base
        except Exception as exc:
            _logger.warning("Не удалось прочитать настройки (%s), используются значения по умолчанию: %s", path, exc)
            return cls()

    def save(self) -> None:
        """Сохранить настройки в файл."""
        path = self.path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            _logger.error("Не удалось сохранить настройки: %s", exc)

    @staticmethod
    def path() -> Path:
        """Путь к файлу настроек."""
        return app_data_dir() / "settings.json"


_current: AppSettings = AppSettings.load()


def get_settings() -> AppSettings:
    """Получить текущий объект настроек (singleton)."""
    return _current


def save_settings() -> None:
    """Сохранить текущие настройки."""
    _current.save()
