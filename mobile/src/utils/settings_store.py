"""Настройки mobile-клиента (JSON в app_data_dir)."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from src.utils.paths import app_data_dir

_logger = logging.getLogger(__name__)


@dataclass
class AppSettings:
    """Пользовательские настройки."""

    server_url: str = "https://your-server.ru"
    last_login: str = ""
    theme: str = "Dark"
    language: str = "ru"
    refresh_token: str = ""

    @classmethod
    def load(cls) -> "AppSettings":
        """Загрузить настройки."""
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
            _logger.warning("Не удалось прочитать настройки: %s", exc)
            return cls()

    def save(self) -> None:
        """Сохранить настройки."""
        path = self.path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            _logger.error("Не удалось сохранить настройки: %s", exc)

    @staticmethod
    def path() -> Path:
        """Путь к файлу."""
        return app_data_dir() / "settings.json"


_current = AppSettings.load()


def get_settings() -> AppSettings:
    """Singleton."""
    return _current


def save_settings() -> None:
    """Сохранить."""
    _current.save()
