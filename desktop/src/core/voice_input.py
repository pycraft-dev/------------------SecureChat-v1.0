"""Голосовой ввод через микрофон с распознаванием речи."""
from __future__ import annotations

import time
from dataclasses import dataclass

import speech_recognition as sr


class VoiceInputError(Exception):
    """Ошибка голосового ввода."""


@dataclass(slots=True)
class VoiceInputService:
    """Сервис распознавания одной голосовой фразы."""

    language: str = "ru-RU"
    timeout_sec: float = 5.0
    phrase_time_limit_sec: float = 12.0
    retries: int = 2

    def __post_init__(self) -> None:
        self._recognizer = sr.Recognizer()

    def transcribe_once(self) -> str:
        """Записать одну фразу с микрофона и вернуть распознанный текст."""
        try:
            with sr.Microphone() as source:
                self._recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = self._recognizer.listen(
                    source,
                    timeout=self.timeout_sec,
                    phrase_time_limit=self.phrase_time_limit_sec,
                )
        except sr.WaitTimeoutError as exc:
            raise VoiceInputError("Не удалось услышать речь, попробуйте еще раз.") from exc
        except OSError as exc:
            raise VoiceInputError("Микрофон недоступен. Проверьте устройство и права Windows.") from exc

        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                text = self._recognizer.recognize_google(audio, language=self.language)
                text = text.strip()
                if not text:
                    raise VoiceInputError("Речь распознана как пустая строка.")
                return text
            except sr.UnknownValueError as exc:
                raise VoiceInputError("Не удалось распознать речь. Говорите чуть медленнее.") from exc
            except sr.RequestError as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(0.5 * attempt)
                    continue
                raise VoiceInputError(
                    "Сервис распознавания временно недоступен. Проверьте интернет и повторите."
                ) from exc

        raise VoiceInputError(f"Ошибка распознавания: {last_error}")
