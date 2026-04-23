"""Автообновление desktop-клиента через опубликованный релиз backend."""
from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from src.core.api_client import ApiClient, ApiError
from src.utils.paths import app_data_dir

_logger = logging.getLogger(__name__)


def check_and_prepare_mandatory_update(
    api: ApiClient,
    *,
    current_version: str,
) -> tuple[bool, str]:
    """Проверить серверный релиз и подготовить обязательное обновление."""
    try:
        release = api.get_current_desktop_release()
    except ApiError as exc:
        return False, f"Проверка обновлений недоступна: {exc}"

    if not release:
        return False, "Активный релиз не опубликован."

    remote_version = str(release.get("version") or "").strip()
    download_url = str(release.get("windows_download_url") or "").strip()
    expected_sha256 = str(release.get("windows_sha256") or "").strip().lower()
    is_mandatory = bool(release.get("is_mandatory", True))
    if not remote_version or not download_url or not expected_sha256:
        return False, "Релиз обновления неполный."
    if not _is_remote_newer(remote_version, current_version):
        return False, "Обновление не требуется."
    if not is_mandatory:
        return False, "Доступно необязательное обновление."
    if sys.platform != "win32":
        return False, "Автообновление реализовано только для Windows."
    if not getattr(sys, "frozen", False):
        return False, "Режим разработки: автообновление EXE пропущено."

    current_exe = Path(sys.executable).resolve()
    if current_exe.suffix.lower() != ".exe":
        return False, "Текущий запуск не из EXE."

    updates_dir = app_data_dir() / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    download_path = updates_dir / f"SecureChat-{remote_version}.exe"
    script_path = updates_dir / f"apply_update_{remote_version}.bat"

    try:
        _download_exe(
            url=download_url,
            destination=download_path,
            headers=_download_headers(download_url, api_base_url=api.base_url, api_headers=api._headers()),
        )
        _verify_sha256(download_path, expected_sha256=expected_sha256)
        _create_apply_script(
            script_path=script_path,
            current_exe=current_exe,
            downloaded_exe=download_path,
        )
        _launch_apply_script(script_path)
    except Exception as exc:  # noqa: BLE001
        _logger.exception("Автообновление не выполнено")
        return False, f"Не удалось подготовить автообновление: {exc}"

    return True, f"Запущено автообновление до версии {remote_version}"


def _download_exe(*, url: str, destination: Path, headers: dict[str, str]) -> None:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                with client.stream("GET", url, headers=headers) as response:
                    if response.status_code != 200:
                        raise RuntimeError(f"HTTP {response.status_code} при загрузке обновления")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with destination.open("wb") as fh:
                        for chunk in response.iter_bytes(1024 * 128):
                            fh.write(chunk)
            if destination.stat().st_size <= 0:
                raise RuntimeError("Файл обновления пустой")
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            _logger.warning("Попытка загрузки обновления %s/3 неуспешна: %s", attempt, exc)
            time.sleep(0.7 * attempt)
    raise RuntimeError(f"Не удалось загрузить обновление: {last_error}")


def _verify_sha256(path: Path, *, expected_sha256: str) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest().lower()
    if actual != expected_sha256.lower():
        raise RuntimeError("SHA256 загруженного EXE не совпадает с опубликованным релизом")


def _download_headers(url: str, *, api_base_url: str, api_headers: dict[str, str]) -> dict[str, str]:
    headers = {
        "User-Agent": api_headers.get("User-Agent", "SecureChat-Desktop"),
    }
    if _is_same_origin(url, api_base_url):
        auth = api_headers.get("Authorization")
        if auth:
            headers["Authorization"] = auth
    return headers


def _is_same_origin(url: str, api_base_url: str) -> bool:
    target = urlparse(url)
    api = urlparse(api_base_url)
    target_port = target.port or (443 if target.scheme == "https" else 80)
    api_port = api.port or (443 if api.scheme == "https" else 80)
    return (
        target.scheme == api.scheme
        and (target.hostname or "").lower() == (api.hostname or "").lower()
        and target_port == api_port
    )


def _create_apply_script(
    *,
    script_path: Path,
    current_exe: Path,
    downloaded_exe: Path,
) -> None:
    content = (
        "@echo off\n"
        "setlocal\n"
        "timeout /t 2 /nobreak >nul\n"
        f'copy /Y "{downloaded_exe}" "{current_exe}" >nul\n'
        f'start "" "{current_exe}"\n'
        f'del /f /q "{downloaded_exe}" >nul 2>nul\n'
        'del /f /q "%~f0" >nul 2>nul\n'
    )
    script_path.write_text(content, encoding="utf-8")


def _launch_apply_script(script_path: Path) -> None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["cmd.exe", "/c", str(script_path)],
        creationflags=creationflags,
        close_fds=True,
    )


def _is_remote_newer(remote_version: str, current_version: str) -> bool:
    return _normalize_version(remote_version) > _normalize_version(current_version)


def _normalize_version(raw: str) -> tuple[int, ...]:
    chunks = re.findall(r"\d+", raw)
    if not chunks:
        return (0,)
    return tuple(int(item) for item in chunks)
