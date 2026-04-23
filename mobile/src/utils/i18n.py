"""Локализация mobile-клиента (общие ключи с desktop)."""
from __future__ import annotations

import json
import logging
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
        path = resource_path("src", "utils", "translations.json")
        try:
            self._data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            _logger.error("i18n load failed: %s", exc)
            self._data = {"ru": {}, "en": {}}

    def set_language(self, language: Language) -> None:
        """Установить язык."""
        if language in ("ru", "en"):
            self._language = language

    @property
    def language(self) -> Language:
        """Активный язык."""
        return self._language

    def t(self, key: str, default: str | None = None) -> str:
        """Получить перевод (fallback RU → EN → ключ)."""
        for lang in (self._language, "ru", "en"):
            value = self._data.get(lang, {}).get(key)
            if value:
                return value
        return default if default is not None else key


translator = Translator()


def t(key: str, default: str | None = None) -> str:
    """Короткий алиас."""
    return translator.t(key, default)
