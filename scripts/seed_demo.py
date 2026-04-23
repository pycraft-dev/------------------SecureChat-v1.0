"""CLI-обёртка для генерации демо-данных SecureChat v2.0.

Запуск из корня репозитория:

    cd backend
    python -m scripts.seed_demo              # идемпотентно: создаст то, чего ещё нет
    python -m scripts.seed_demo --reset      # предварительно очистит модули

Учётные записи (пароль всегда ``pass123``):
    admin     — Администратор     (admin)
    worker1-3 — Рабочий N         (worker)
    constr1-2 — Конструктор N     (constructor)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.db.base import engine
from app.services.demo_seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")


def main() -> None:
    """CLI-входная точка."""
    parser = argparse.ArgumentParser(description="Seed demo data for SecureChat v2.0")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Перед вставкой очистить модули и неадминских пользователей",
    )
    args = parser.parse_args()
    try:
        asyncio.run(seed(reset=args.reset))
    finally:
        asyncio.run(engine.dispose())


if __name__ == "__main__":
    main()
