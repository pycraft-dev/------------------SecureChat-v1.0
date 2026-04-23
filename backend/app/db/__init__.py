"""Слой работы с БД: модели, движок, сессии.

Импортируем модули моделей, чтобы зарегистрировать их в `Base.metadata`
до того, как Alembic/SQLAlchemy начнут работать со схемой.
"""
from __future__ import annotations

from app.db import models  # noqa: F401
from app.db import production_models  # noqa: F401
