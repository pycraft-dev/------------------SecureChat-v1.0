"""Генерация демо-данных для MVP v2.0: пользователи, брак, схемы, отчёты.

Используется как из CLI (``scripts/seed_demo.py``), так и из ``main.py``
по флагу ``DEMO_SEED_ON_STARTUP=true``.
"""
from __future__ import annotations

import logging
import random
from datetime import date, datetime, timedelta, timezone

from faker import Faker
from sqlalchemy import delete, select

from app.core.security import hash_password
from app.db.base import Base, SessionLocal, engine
from app.db.models import AuditEvent, Message, Session, User, UserRole
from app.db.production_models import (
    DailyReport,
    DailyReportStatus,
    Defect,
    DefectComment,
    DefectStatus,
    SchemeApprovalStatus,
    SchemeChange,
    SchemeVersion,
)

_logger = logging.getLogger("demo_seed")

_WORKSHOPS = ["Цех 1", "Цех 2", "Сборочный", "Покраска", "Испытания"]


async def _reset(db) -> None:
    """Очистить данные модулей и неадминских пользователей."""
    _logger.info("reset: удаляем данные модулей и пользователей кроме admin")
    for model in (
        DefectComment,
        Defect,
        SchemeVersion,
        SchemeChange,
        DailyReport,
        AuditEvent,
        Message,
        Session,
    ):
        await db.execute(delete(model))
    await db.execute(delete(User).where(User.login != "admin"))
    await db.commit()


async def _ensure_user(
    db, *, login: str, password: str, display_name: str, role: str
) -> User:
    existing = await db.scalar(select(User).where(User.login == login))
    if existing is not None:
        existing.password_hash = hash_password(password)
        existing.role = role
        existing.is_active = True
        existing.display_name = display_name
        await db.commit()
        await db.refresh(existing)
        return existing
    user = User(
        login=login,
        display_name=display_name,
        password_hash=hash_password(password),
        role=role,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _seed_defects(db, faker: Faker, workers: list[User]) -> None:
    existing = await db.scalar(select(Defect).limit(1))
    if existing is not None:
        return
    for _ in range(random.randint(8, 14)):
        author = random.choice(workers)
        defect = Defect(
            author_id=author.id,
            workshop=random.choice(_WORKSHOPS),
            description=faker.sentence(nb_words=random.randint(8, 18)),
            status=random.choice(DefectStatus.ALL),
            photo_file_id=None,
        )
        db.add(defect)
    await db.commit()


async def _seed_schemes(db, faker: Faker, constructors: list[User]) -> None:
    existing = await db.scalar(select(SchemeChange).limit(1))
    if existing is not None:
        return
    for _ in range(random.randint(5, 10)):
        constructor = random.choice(constructors)
        scheme = SchemeChange(
            constructor_id=constructor.id,
            title=faker.sentence(nb_words=random.randint(3, 6)).rstrip("."),
            description=faker.text(max_nb_chars=280),
            scheme_link=faker.url() if random.random() < 0.3 else None,
            current_version=random.randint(1, 3),
            approval_status=random.choice(SchemeApprovalStatus.ALL),
            workshop=random.choice(_WORKSHOPS),
        )
        db.add(scheme)
        await db.flush()
        for v in range(1, scheme.current_version + 1):
            db.add(
                SchemeVersion(
                    scheme_id=scheme.id,
                    version_number=v,
                    notes=faker.sentence(nb_words=6),
                    uploaded_by=constructor.id,
                )
            )
    await db.commit()


async def _seed_daily_reports(db, faker: Faker, employees: list[User]) -> None:
    existing = await db.scalar(select(DailyReport).limit(1))
    if existing is not None:
        return
    today = date.today()
    for employee in employees:
        for delta in range(random.randint(3, 6)):
            report_date = today - timedelta(days=delta)
            tasks = [
                {
                    "text": faker.sentence(nb_words=random.randint(4, 9)),
                    "done": random.random() < 0.6,
                }
                for _ in range(random.randint(3, 6))
            ]
            status = random.choice(DailyReportStatus.ALL)
            db.add(
                DailyReport(
                    employee_id=employee.id,
                    report_date=report_date,
                    tasks=tasks,
                    status=status,
                    submitted_at=(
                        datetime.now(tz=timezone.utc)
                        if status != DailyReportStatus.DRAFT
                        else None
                    ),
                )
            )
    await db.commit()


async def seed(*, reset: bool = False) -> None:
    """Выполнить полную генерацию демо-данных (идемпотентно)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        if reset:
            await _reset(db)

        admin = await _ensure_user(
            db,
            login="admin",
            password="pass123",
            display_name="Администратор",
            role=UserRole.ADMIN.value,
        )
        workers = [
            await _ensure_user(
                db,
                login=f"worker{i}",
                password="pass123",
                display_name=f"Рабочий {i}",
                role=UserRole.WORKER.value,
            )
            for i in range(1, 4)
        ]
        constructors = [
            await _ensure_user(
                db,
                login=f"constr{i}",
                password="pass123",
                display_name=f"Конструктор {i}",
                role=UserRole.CONSTRUCTOR.value,
            )
            for i in range(1, 3)
        ]
        _logger.info(
            "users ready: admin=%s workers=%s constructors=%s",
            admin.login,
            [w.login for w in workers],
            [c.login for c in constructors],
        )

        faker = Faker("ru_RU")
        await _seed_defects(db, faker, workers + [admin])
        await _seed_schemes(db, faker, constructors + [admin])
        await _seed_daily_reports(db, faker, workers + constructors)
        _logger.info("demo data seeded (idempotent)")
