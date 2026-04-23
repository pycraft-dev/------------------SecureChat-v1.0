"""Гибридные уведомления (Email + Telegram) с fallback в лог.

Всё поведение управляется переменными окружения:
- ``NOTIFY_ENABLED`` — глобальный выключатель (по умолчанию ``false``);
- SMTP_* — параметры почты;
- TELEGRAM_* — токен бота и chat_id.

При недоступности канала (таймаут/ошибка) событие пишется в журнал и
считается доставленным «в лог» — приложение не падает.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from typing import Any

import httpx

from app.core.config import get_settings

_logger = logging.getLogger("notifications")

_SEND_TIMEOUT = 6.0


class NotificationResult:
    """Результат отправки уведомления."""

    def __init__(self, channel: str, ok: bool, detail: str) -> None:
        self.channel = channel
        self.ok = ok
        self.detail = detail

    def as_dict(self) -> dict[str, Any]:
        return {"channel": self.channel, "ok": self.ok, "detail": self.detail}


def _send_email(subject: str, body: str) -> NotificationResult:
    """Попытаться отправить письмо по SMTP."""
    settings = get_settings()
    host = settings.smtp_host
    user = settings.smtp_user
    password = settings.smtp_password
    recipient = settings.notify_email_to or user
    if not host or not recipient:
        return NotificationResult("email", False, "smtp_not_configured")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = user or "securechat@localhost"
    message["To"] = recipient
    message.set_content(body)

    try:
        context = ssl.create_default_context()
        if int(settings.smtp_port) == 465:
            with smtplib.SMTP_SSL(host, settings.smtp_port, timeout=_SEND_TIMEOUT, context=context) as smtp:
                if user and password:
                    smtp.login(user, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, settings.smtp_port, timeout=_SEND_TIMEOUT) as smtp:
                smtp.ehlo()
                try:
                    smtp.starttls(context=context)
                    smtp.ehlo()
                except smtplib.SMTPException:
                    pass
                if user and password:
                    smtp.login(user, password)
                smtp.send_message(message)
        return NotificationResult("email", True, "sent")
    except Exception as exc:  # noqa: BLE001
        _logger.warning("email fallback: %s", exc)
        return NotificationResult("email", False, f"error:{exc.__class__.__name__}")


def _send_telegram(text: str) -> NotificationResult:
    """Отправить сообщение через Telegram Bot API."""
    settings = get_settings()
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if not token or not chat_id:
        return NotificationResult("telegram", False, "telegram_not_configured")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with httpx.Client(timeout=_SEND_TIMEOUT) as client:
            response = client.post(
                url,
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            )
        if response.status_code != 200:
            return NotificationResult(
                "telegram", False, f"http_{response.status_code}"
            )
        return NotificationResult("telegram", True, "sent")
    except Exception as exc:  # noqa: BLE001
        _logger.warning("telegram fallback: %s", exc)
        return NotificationResult("telegram", False, f"error:{exc.__class__.__name__}")


def notify(subject: str, body: str) -> list[NotificationResult]:
    """Отправить уведомление по всем доступным каналам.

    Алгоритм:
    1. Если ``NOTIFY_ENABLED=false`` → только лог.
    2. Параллельно пытаемся email и telegram; ошибки не ломают пайплайн.
    3. Итог каждого канала логируется (JSON в audit.log) и возвращается наверх.
    """
    settings = get_settings()
    if not settings.notify_enabled:
        _logger.info("notify[disabled]: %s | %s", subject, body[:200])
        return [NotificationResult("log", True, "disabled")]

    results: list[NotificationResult] = []
    lock = threading.Lock()

    def worker(fn):
        result = fn()
        with lock:
            results.append(result)
            _logger.info(
                "notify %s ok=%s detail=%s",
                result.channel,
                result.ok,
                result.detail,
            )

    threads = [
        threading.Thread(target=worker, args=(lambda: _send_email(subject, body),)),
        threading.Thread(target=worker, args=(lambda: _send_telegram(f"{subject}\n\n{body}"),)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=_SEND_TIMEOUT + 2)

    if not any(r.ok for r in results):
        _logger.warning(
            "notify fallback-only: %s — каналы недоступны, сохраняем в журнал",
            subject,
        )
    return results
