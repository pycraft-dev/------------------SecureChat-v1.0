"""Вспомогательные пути. Работает и в режиме .py, и в собранном .exe."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_path(*parts: str) -> Path:
    """Путь к ресурсу относительно корня приложения (dev и PyInstaller).

    В режиме PyInstaller использует `sys._MEIPASS`, иначе — корень desktop/.
    """
    base: Path
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        base = Path(meipass)
    else:
        base = Path(__file__).resolve().parent.parent.parent
    return base.joinpath(*parts)


def app_data_dir() -> Path:
    """Папка для пользовательских данных (кэш, настройки)."""
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = root / "SecureChat"
    path.mkdir(parents=True, exist_ok=True)
    return path
