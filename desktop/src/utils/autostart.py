"""Управление автозапуском приложения в Windows (реестр HKCU Run)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

_logger = logging.getLogger(__name__)

_REG_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_APP_NAME = "SecureChat"


def _current_command() -> str:
    """Команда для автозапуска (EXE или python main.py)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    main = Path(__file__).resolve().parent.parent.parent / "main.py"
    return f'"{sys.executable}" "{main}"'


def is_windows() -> bool:
    """Проверить, что ОС — Windows."""
    return sys.platform == "win32"


def enable_autostart() -> bool:
    """Добавить приложение в автозапуск Windows."""
    if not is_windows():
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, _APP_NAME, 0, winreg.REG_SZ, _current_command())
        return True
    except Exception as exc:
        _logger.error("Не удалось включить автозапуск: %s", exc)
        return False


def disable_autostart() -> bool:
    """Убрать приложение из автозапуска Windows."""
    if not is_windows():
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, _APP_NAME)
            except FileNotFoundError:
                return True
        return True
    except Exception as exc:
        _logger.error("Не удалось отключить автозапуск: %s", exc)
        return False


def is_autostart_enabled() -> bool:
    """Проверить, что автозапуск включён."""
    if not is_windows():
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_KEY_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, _APP_NAME)
        return True
    except FileNotFoundError:
        return False
    except Exception as exc:
        _logger.warning("Не удалось проверить автозапуск: %s", exc)
        return False
