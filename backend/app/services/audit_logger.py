"""Журналирование изменений производственных модулей (БД + файл аудита)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import audit as audit_file
from app.db.models import AuditEvent

_logger = logging.getLogger(__name__)


async def log_event(
    db: AsyncSession,
    *,
    action: str,
    user_id: int | None,
    target: str | None = None,
    details: dict[str, Any] | None = None,
    ip: str | None = None,
    commit: bool = True,
) -> None:
    """Записать событие в audit.log и таблицу audit_events.

    Используется для любых CRUD-операций в модулях брака/схем/ежедневных отчётов.
    """
    try:
        audit_file(action, user_id=user_id, target=target, ip=ip, details=details)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("Не удалось записать audit.log: %s", exc)

    try:
        event = AuditEvent(
            user_id=user_id,
            action=action,
            target=target,
            ip=ip,
            details=details,
        )
        db.add(event)
        if commit:
            await db.commit()
        else:
            await db.flush()
    except Exception as exc:  # noqa: BLE001
        _logger.warning("Не удалось записать audit_events: %s", exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass


def action_name(module: str, op: str) -> str:
    """Сформировать имя действия: ``defect.create``, ``scheme.update`` и т.д."""
    return f"{module}.{op}"
