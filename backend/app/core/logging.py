"""Настройка логирования с ротацией файлов и отдельным audit.log."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from app.core.config import get_settings

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_MAX_BYTES = 10 * 1024 * 1024
_BACKUP_COUNT = 3

_logging_initialized = False


def setup_logging() -> None:
    """Инициализировать логирование (app.log + audit.log, консоль)."""
    global _logging_initialized
    if _logging_initialized:
        return

    settings = get_settings()
    logs_dir: Path = settings.logs_path

    root = logging.getLogger()
    root.setLevel(settings.log_level)
    root.handlers.clear()

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.addHandler(console)

    app_handler = RotatingFileHandler(
        logs_dir / "app.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    app_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.addHandler(app_handler)

    audit_logger = logging.getLogger("audit")
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False
    audit_logger.handlers.clear()
    audit_handler = RotatingFileHandler(
        logs_dir / "audit.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    audit_handler.setFormatter(logging.Formatter("%(message)s"))
    audit_logger.addHandler(audit_handler)

    _logging_initialized = True


def audit(
    action: str,
    *,
    user_id: int | None = None,
    target: str | None = None,
    ip: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Записать событие в audit.log (JSON-строка в файл)."""
    payload = {
        "ts": datetime.now(tz=timezone.utc).isoformat(),
        "action": action,
        "user_id": user_id,
        "target": target,
        "ip": ip,
        "details": details or {},
    }
    logging.getLogger("audit").info(json.dumps(payload, ensure_ascii=False))
