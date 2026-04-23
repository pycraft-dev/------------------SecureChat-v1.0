"""Простая локализация: загрузка translations.json и выбор активного языка."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

from src.utils.paths import resource_path

_logger = logging.getLogger(__name__)

Language = Literal["ru", "en"]


class Translator:
    """Хранит словари переводов и активный язык."""

    def __init__(self, language: Language = "ru") -> None:
        self._language: Language = language
        self._data: dict[str, dict[str, str]] = {}
        self._load()

    def _load(self) -> None:
        path: Path = resource_path("src", "utils", "translations.json")
        try:
            self._data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            _logger.error("Не удалось загрузить переводы из %s: %s", path, exc)
            self._data = {"ru": {}, "en": {}}

    @property
    def language(self) -> Language:
        """Текущий язык."""
        return self._language

    def set_language(self, language: Language) -> None:
        """Установить активный язык."""
        if language in ("ru", "en"):
            self._language = language

    def t(self, key: str, default: str | None = None) -> str:
        """Получить перевод по ключу; при отсутствии — fallback на RU → EN → ключ."""
        for lang in (self._language, "ru", "en"):
            value = self._data.get(lang, {}).get(key)
            if value:
                return value
        return default if default is not None else key


translator = Translator()


def t(key: str, default: str | None = None) -> str:
    """Короткий алиас для перевода."""
    return translator.t(key, default)
