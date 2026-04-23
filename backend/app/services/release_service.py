"""Сервис управления релизами desktop-клиента."""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import audit
from app.db.models import DesktopRelease
from app.models.schemas import DesktopReleaseCreate


async def get_active_release(db: AsyncSession) -> DesktopRelease | None:
    """Вернуть активный релиз desktop-клиента."""
    row = await db.execute(
        select(DesktopRelease)
        .where(DesktopRelease.is_active.is_(True))
        .order_by(DesktopRelease.created_at.desc())
        .limit(1)
    )
    return row.scalars().first()


async def publish_release(
    db: AsyncSession,
    *,
    payload: DesktopReleaseCreate,
    actor_id: int,
) -> DesktopRelease:
    """Опубликовать релиз и сделать его активным для всех клиентов."""
    if bool(payload.android_download_url.strip()) != bool(payload.android_sha256.strip()):
        raise ValueError("Для Android укажите и URL, и SHA256 (или оставьте оба поля пустыми)")

    await db.execute(update(DesktopRelease).values(is_active=False))
    release = DesktopRelease(
        version=payload.version.strip(),
        windows_download_url=payload.windows_download_url.strip(),
        windows_sha256=payload.windows_sha256.strip().lower(),
        android_download_url=payload.android_download_url.strip(),
        android_sha256=payload.android_sha256.strip().lower(),
        notes=payload.notes.strip(),
        is_mandatory=payload.is_mandatory,
        is_active=True,
        created_by=actor_id,
    )
    db.add(release)
    await db.commit()
    await db.refresh(release)
    audit(
        "admin.release_publish",
        user_id=actor_id,
        target=payload.version.strip(),
        details={
            "is_mandatory": payload.is_mandatory,
            "windows_download_url": payload.windows_download_url.strip(),
            "windows_sha256": payload.windows_sha256.strip().lower(),
            "android_download_url": payload.android_download_url.strip(),
        },
    )
    return release
