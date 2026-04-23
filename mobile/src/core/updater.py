"""Проверка наличия Android-обновления на backend."""
from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from src.utils.paths import app_data_dir


@dataclass(slots=True)
class AndroidUpdateDecision:
    """Результат проверки Android-обновления."""

    needs_update: bool
    is_mandatory: bool
    remote_version: str
    download_url: str
    expected_sha256: str
    reason: str


def check_android_release_update(*, current_version: str, release: dict | None) -> AndroidUpdateDecision:
    """Проверить, нужно ли обновление Android-клиента."""
    if not release:
        return AndroidUpdateDecision(False, False, "", "", "", "Активный Android-релиз не опубликован")

    remote_version = str(release.get("version") or "").strip()
    download_url = str(release.get("android_download_url") or "").strip()
    release_sha256 = str(release.get("android_sha256") or "").strip().lower()
    is_mandatory = bool(release.get("is_mandatory", True))

    if not remote_version or not download_url or not release_sha256:
        return AndroidUpdateDecision(False, False, remote_version, download_url, release_sha256, "Android-релиз неполный")
    if not _is_remote_newer(remote_version, current_version):
        return AndroidUpdateDecision(
            False,
            is_mandatory,
            remote_version,
            download_url,
            release_sha256,
            "Обновление не требуется",
        )

    return AndroidUpdateDecision(
        True,
        is_mandatory,
        remote_version,
        download_url,
        release_sha256,
        "Найдена новая версия",
    )


def prepare_android_apk_update(
    *,
    api: Any,
    decision: AndroidUpdateDecision,
    progress_callback: Callable[[float, str], None] | None = None,
) -> Path:
    """Скачать APK обновления и проверить его SHA256."""
    if not decision.needs_update:
        raise RuntimeError("Обновление не требуется")

    updates_dir = app_data_dir() / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    apk_path = updates_dir / f"SecureChat-{decision.remote_version}.apk"
    headers = _download_headers(
        decision.download_url,
        api_base_url=str(getattr(api, "base_url", "")),
        api_headers=_safe_api_headers(api),
    )
    _download_file(
        url=decision.download_url,
        destination=apk_path,
        headers=headers,
        progress_callback=progress_callback,
    )
    if progress_callback is not None:
        progress_callback(1.0, "Проверка подписи релиза...")
    _verify_sha256(apk_path, expected_sha256=decision.expected_sha256)
    return apk_path


def launch_android_apk_installer(apk_path: Path) -> None:
    """Запустить системный установщик APK на Android."""
    if "ANDROID_ARGUMENT" not in os.environ:
        raise RuntimeError("Установка APK поддерживается только на Android")

    from jnius import autoclass  # type: ignore

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    File = autoclass("java.io.File")
    BuildVersion = autoclass("android.os.Build$VERSION")

    activity = PythonActivity.mActivity
    context = activity.getApplicationContext()
    apk_file = File(str(apk_path))
    intent = Intent(Intent.ACTION_VIEW)
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    if BuildVersion.SDK_INT >= 24:
        try:
            FileProvider = autoclass("androidx.core.content.FileProvider")
            authority = f"{context.getPackageName()}.fileprovider"
            uri = FileProvider.getUriForFile(context, authority, apk_file)
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        except Exception:
            uri = Uri.fromFile(apk_file)
    else:
        uri = Uri.fromFile(apk_file)

    intent.setDataAndType(uri, "application/vnd.android.package-archive")
    activity.startActivity(intent)


def _is_remote_newer(remote_version: str, current_version: str) -> bool:
    return _normalize_version(remote_version) > _normalize_version(current_version)


def _normalize_version(raw: str) -> tuple[int, ...]:
    chunks = re.findall(r"\d+", raw)
    if not chunks:
        return (0,)
    return tuple(int(item) for item in chunks)


def _safe_api_headers(api: Any) -> dict[str, str]:
    try:
        headers = api._headers()  # noqa: SLF001
        return headers if isinstance(headers, dict) else {}
    except Exception:
        return {}


def _download_file(
    *,
    url: str,
    destination: Path,
    headers: dict[str, str],
    progress_callback: Callable[[float, str], None] | None = None,
) -> None:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=120) as response:
                if response.status_code != 200:
                    raise RuntimeError(f"HTTP {response.status_code} при загрузке APK")
                total = int(response.headers.get("Content-Length") or 0)
                downloaded = 0
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("wb") as fh:
                    for chunk in response.iter_content(1024 * 128):
                        if chunk:
                            fh.write(chunk)
                            downloaded += len(chunk)
                            if progress_callback is not None and total > 0:
                                progress = min(downloaded / total, 1.0)
                                progress_callback(progress, "Загрузка APK...")
            if progress_callback is not None and total <= 0:
                progress_callback(1.0, "Загрузка APK завершена")
            if destination.stat().st_size <= 0:
                raise RuntimeError("Файл APK пустой")
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(0.7 * attempt)
    raise RuntimeError(f"Не удалось скачать APK: {last_error}")


def _verify_sha256(path: Path, *, expected_sha256: str) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest().lower()
    if actual != expected_sha256.lower():
        raise RuntimeError("SHA256 загруженного APK не совпадает с релизом")


def _download_headers(url: str, *, api_base_url: str, api_headers: dict[str, str]) -> dict[str, str]:
    headers = {
        "User-Agent": api_headers.get("User-Agent", "SecureChat-Mobile"),
    }
    if _is_same_origin(url, api_base_url):
        auth = api_headers.get("Authorization")
        if auth:
            headers["Authorization"] = auth
    return headers


def _is_same_origin(url: str, api_base_url: str) -> bool:
    target = urlparse(url)
    api = urlparse(api_base_url)
    if not target.scheme or not api.scheme:
        return False
    target_port = target.port or (443 if target.scheme == "https" else 80)
    api_port = api.port or (443 if api.scheme == "https" else 80)
    return (
        target.scheme == api.scheme
        and (target.hostname or "").lower() == (api.hostname or "").lower()
        and target_port == api_port
    )
