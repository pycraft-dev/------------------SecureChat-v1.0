"""Пути для mobile-клиента (работает в Kivy и собранном APK)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def app_root() -> Path:
    """Корневой путь приложения mobile/."""
    return Path(__file__).resolve().parent.parent.parent


def resource_path(*parts: str) -> Path:
    """Путь к ресурсу приложения (assets / translations)."""
    return app_root().joinpath(*parts)


def app_data_dir() -> Path:
    """Папка пользовательских данных (кэш, настройки)."""
    if "ANDROID_ARGUMENT" in os.environ:
        try:
            from android.storage import app_storage_path  # type: ignore

            base = Path(app_storage_path())
        except Exception:
            base = Path.home()
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path.home() / ".local" / "share"
    path = base / "SecureChat"
    path.mkdir(parents=True, exist_ok=True)
    return path
