"""Роутер автообновления desktop-клиента."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.base import get_session
from app.db.models import User
from app.models.schemas import AndroidReleaseOut, DesktopReleaseOut
from app.services import release_service

router = APIRouter(prefix="/updates", tags=["updates"])


@router.get("/desktop/current", response_model=DesktopReleaseOut | None)
async def current_desktop_release(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DesktopReleaseOut | None:
    """Вернуть текущий активный релиз desktop-клиента."""
    release = await release_service.get_active_release(db)
    if release is None:
        return None
    return DesktopReleaseOut.model_validate(release)


@router.get("/android/current", response_model=AndroidReleaseOut | None)
async def current_android_release(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> AndroidReleaseOut | None:
    """Вернуть текущий активный Android-релиз."""
    release = await release_service.get_active_release(db)
    if release is None:
        return None
    if not (release.android_download_url or "").strip():
        return None
    if not (release.android_sha256 or "").strip():
        return None
    return AndroidReleaseOut.model_validate(release)
