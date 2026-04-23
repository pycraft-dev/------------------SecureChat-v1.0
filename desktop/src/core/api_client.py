"""REST-клиент SecureChat (синхронный httpx-клиент с retry и refresh-token)."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import httpx

from src import __version__ as APP_VERSION

_logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Ошибка взаимодействия с сервером SecureChat."""


class ApiClient:
    """Синхронный клиент поверх httpx (для запусков из фоновых потоков Tk)."""

    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout, verify=True)
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self._retry_count = 3
        self._retry_delay = 0.7

    def close(self) -> None:
        """Закрыть HTTP-клиент."""
        self._client.close()

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": f"SecureChat-Desktop/{APP_VERSION}"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Выполнить запрос с ретраями и авто-обновлением access-токена."""
        last_exc: Exception | None = None
        for attempt in range(1, self._retry_count + 1):
            try:
                response = self._client.request(method, url, headers=self._headers(), **kwargs)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                _logger.warning("HTTP %s %s: сеть (%s), попытка %s/%s", method, url, exc, attempt, self._retry_count)
                time.sleep(self._retry_delay * attempt)
                continue

            if response.status_code == 401 and self.refresh_token and url != "/auth/refresh":
                if self._try_refresh():
                    continue
            return response

        raise ApiError(f"Сеть недоступна: {last_exc}")

    def _try_refresh(self) -> bool:
        """Попытаться обновить access-токен по refresh-токену."""
        if not self.refresh_token:
            return False
        try:
            response = self._client.post(
                "/auth/refresh", json={"refresh_token": self.refresh_token}, timeout=10.0
            )
        except httpx.HTTPError as exc:
            _logger.warning("refresh-токен не обновлён: %s", exc)
            return False
        if response.status_code != 200:
            return False
        payload = response.json()
        self.access_token = payload.get("access_token")
        self.refresh_token = payload.get("refresh_token")
        return True

    def login(self, login: str, password: str) -> dict:
        """Войти; сохраняет access+refresh токены в клиенте."""
        response = self._request("POST", "/auth/login", json={"login": login, "password": password})
        if response.status_code != 200:
            raise ApiError(_extract_error(response))
        payload = response.json()
        self.access_token = payload["access_token"]
        self.refresh_token = payload["refresh_token"]
        return payload

    def register(self, login: str, password: str, display_name: str = "") -> dict:
        """Регистрация отключена на сервере (MVP v2.0 — 403).

        Метод сохранён для совместимости и вернёт понятную ошибку.
        """
        raise ApiError(
            "Публичная регистрация отключена. Обратитесь к администратору."
        )

    def login_with_refresh(self, refresh_token: str) -> dict:
        """Восстановить сессию по refresh-токену."""
        response = self._request("POST", "/auth/refresh", json={"refresh_token": refresh_token})
        if response.status_code != 200:
            raise ApiError(_extract_error(response))
        payload = response.json()
        self.access_token = payload["access_token"]
        self.refresh_token = payload["refresh_token"]
        return payload

    def logout(self, refresh_token: str) -> None:
        """Отозвать refresh-токен на сервере."""
        try:
            self._request("POST", "/auth/logout", json={"refresh_token": refresh_token})
        finally:
            self.access_token = None
            self.refresh_token = None

    def apply_tokens(self, access: str, refresh: str) -> None:
        """Вручную установить токены (после восстановления из кэша)."""
        self.access_token = access
        self.refresh_token = refresh

    def me(self) -> dict:
        """Получить данные текущего пользователя."""
        response = self._request("GET", "/users/me")
        _ensure_ok(response)
        return response.json()

    def list_users(self) -> list[dict]:
        """Список пользователей для боковой панели."""
        response = self._request("GET", "/users")
        _ensure_ok(response)
        return response.json()

    def admin_create_user(
        self,
        *,
        login: str,
        password: str,
        display_name: str,
        role: str = "user",
    ) -> dict:
        """Создать пользователя (только admin)."""
        payload = {
            "login": login,
            "password": password,
            "display_name": display_name,
            "role": role,
        }
        response = self._request("POST", "/admin/users", json=payload)
        _ensure_ok(response)
        return response.json()

    def admin_update_user(self, user_id: int, **updates: Any) -> dict:
        """Обновить пользователя (только admin)."""
        payload = {k: v for k, v in updates.items() if v is not None}
        response = self._request("PATCH", f"/admin/users/{user_id}", json=payload)
        _ensure_ok(response)
        return response.json()

    def admin_get_current_desktop_release(self) -> dict | None:
        """Текущий активный релиз desktop-клиента (только admin)."""
        response = self._request("GET", "/admin/releases/desktop/current")
        _ensure_ok(response)
        data = response.json()
        return data if isinstance(data, dict) else None

    def admin_publish_desktop_release(
        self,
        *,
        version: str,
        windows_download_url: str,
        windows_sha256: str,
        notes: str,
        is_mandatory: bool = True,
        android_download_url: str = "",
        android_sha256: str = "",
    ) -> dict:
        """Опубликовать новый релиз desktop-клиента (только admin)."""
        payload = {
            "version": version,
            "windows_download_url": windows_download_url,
            "windows_sha256": windows_sha256,
            "android_download_url": android_download_url,
            "android_sha256": android_sha256,
            "notes": notes,
            "is_mandatory": is_mandatory,
        }
        response = self._request("POST", "/admin/releases/desktop/publish", json=payload)
        _ensure_ok(response)
        return response.json()

    def get_current_desktop_release(self) -> dict | None:
        """Текущий активный релиз desktop-клиента (для всех авторизованных)."""
        response = self._request("GET", "/updates/desktop/current")
        _ensure_ok(response)
        data = response.json()
        return data if isinstance(data, dict) else None

    def get_messages(self, peer_id: int, limit: int = 100, before_id: int | None = None) -> list[dict]:
        """История переписки с пользователем."""
        params: dict[str, Any] = {"peer_id": peer_id, "limit": limit}
        if before_id is not None:
            params["before_id"] = before_id
        response = self._request("GET", "/messages", params=params)
        _ensure_ok(response)
        return response.json()

    def post_message(self, *, peer_id: int, text: str, attached_file_id: int | None = None) -> dict:
        """Отправить сообщение."""
        payload: dict[str, Any] = {"recipient_id": peer_id, "text": text}
        if attached_file_id is not None:
            payload["attached_file_id"] = attached_file_id
        response = self._request("POST", "/messages", json=payload)
        _ensure_ok(response)
        return response.json()

    def upload_file(self, path: Path, recipient_id: int | None = None) -> dict:
        """Загрузить файл на сервер."""
        data: dict[str, Any] = {}
        if recipient_id is not None:
            data["recipient_id"] = str(recipient_id)
        with path.open("rb") as fh:
            files = {"upload": (path.name, fh)}
            response = self._request("POST", "/files/upload", files=files, data=data)
        _ensure_ok(response)
        return response.json()

    def download_file(self, file_id: int, save_to: Path) -> None:
        """Скачать файл и сохранить по указанному пути."""
        with self._client.stream(
            "GET", f"/files/download/{file_id}", headers=self._headers(), timeout=60.0
        ) as response:
            if response.status_code != 200:
                raise ApiError(_extract_error(response))
            save_to.parent.mkdir(parents=True, exist_ok=True)
            with save_to.open("wb") as fh:
                for chunk in response.iter_bytes(1024 * 64):
                    fh.write(chunk)

    def download_file_bytes(self, file_id: int) -> bytes:
        """Скачать файл и вернуть его содержимое в памяти."""
        response = self._request("GET", f"/files/download/{file_id}")
        if response.status_code != 200:
            raise ApiError(_extract_error(response))
        return response.content

    def file_info(self, file_id: int) -> dict:
        """Получить метаданные файла (имя, mime, размер)."""
        response = self._request("GET", f"/files/{file_id}")
        _ensure_ok(response)
        return response.json()

    # ========================================================
    #  Производственные модули (MVP v2.0)
    # ========================================================

    def list_defects(self, **filters: Any) -> list[dict]:
        """Список заявок по браку. Фильтры: status, workshop, author_id, date_from/date_to."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        response = self._request("GET", "/defects", params=params)
        _ensure_ok(response)
        return response.json()

    def create_defect(self, *, description: str, photo_file_id: int, workshop: str = "") -> dict:
        """Создать заявку по браку."""
        payload = {
            "description": description,
            "photo_file_id": photo_file_id,
            "workshop": workshop,
        }
        response = self._request("POST", "/defects", json=payload)
        _ensure_ok(response)
        return response.json()

    def update_defect(self, defect_id: int, **updates: Any) -> dict:
        """Обновить заявку (status/description/workshop/photo_file_id)."""
        payload = {k: v for k, v in updates.items() if v is not None}
        response = self._request("PATCH", f"/defects/{defect_id}", json=payload)
        _ensure_ok(response)
        return response.json()

    def get_defect(self, defect_id: int) -> dict:
        """Заявка + комментарии."""
        response = self._request("GET", f"/defects/{defect_id}")
        _ensure_ok(response)
        return response.json()

    def add_defect_comment(
        self,
        defect_id: int,
        *,
        text: str,
        status_change: str | None = None,
        screenshot_file_id: int | None = None,
    ) -> dict:
        """Добавить комментарий к заявке."""
        payload: dict[str, Any] = {"text": text}
        if status_change is not None:
            payload["status_change"] = status_change
        if screenshot_file_id is not None:
            payload["screenshot_file_id"] = screenshot_file_id
        response = self._request("POST", f"/defects/{defect_id}/comments", json=payload)
        _ensure_ok(response)
        return response.json()

    def list_schemes(self, **filters: Any) -> list[dict]:
        """Список правок схем."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        response = self._request("GET", "/schematics", params=params)
        _ensure_ok(response)
        return response.json()

    def create_scheme(
        self,
        *,
        title: str,
        description: str = "",
        scheme_link: str | None = None,
        workshop: str = "",
        file_id: int | None = None,
    ) -> dict:
        """Создать правку схемы."""
        payload: dict[str, Any] = {
            "title": title,
            "description": description,
            "workshop": workshop,
        }
        if scheme_link is not None:
            payload["scheme_link"] = scheme_link
        if file_id is not None:
            payload["file_id"] = file_id
        response = self._request("POST", "/schematics", json=payload)
        _ensure_ok(response)
        return response.json()

    def update_scheme(self, scheme_id: int, **updates: Any) -> dict:
        """Обновить правку."""
        payload = {k: v for k, v in updates.items() if v is not None}
        response = self._request("PATCH", f"/schematics/{scheme_id}", json=payload)
        _ensure_ok(response)
        return response.json()

    def list_scheme_versions(self, scheme_id: int) -> list[dict]:
        """Версии схемы."""
        response = self._request("GET", f"/schematics/{scheme_id}/versions")
        _ensure_ok(response)
        return response.json()

    def add_scheme_version(self, scheme_id: int, *, file_id: int | None, notes: str = "") -> dict:
        """Добавить новую версию."""
        payload = {"file_id": file_id, "notes": notes}
        response = self._request("POST", f"/schematics/{scheme_id}/versions", json=payload)
        _ensure_ok(response)
        return response.json()

    def list_daily_reports(self, **filters: Any) -> list[dict]:
        """Список ежедневных отчётов."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        response = self._request("GET", "/daily-reports", params=params)
        _ensure_ok(response)
        return response.json()

    def upsert_daily_report(self, *, report_date: str, tasks: list[dict]) -> dict:
        """Создать/обновить черновик отчёта за дату (ISO YYYY-MM-DD)."""
        payload = {"report_date": report_date, "tasks": tasks}
        response = self._request("POST", "/daily-reports", json=payload)
        _ensure_ok(response)
        return response.json()

    def update_daily_report(self, report_id: int, **updates: Any) -> dict:
        """Обновить отчёт."""
        payload = {k: v for k, v in updates.items() if v is not None}
        response = self._request("PATCH", f"/daily-reports/{report_id}", json=payload)
        _ensure_ok(response)
        return response.json()

    def submit_daily_report(self, report_id: int) -> dict:
        """Отправить отчёт."""
        response = self._request("POST", f"/daily-reports/{report_id}/submit")
        _ensure_ok(response)
        return response.json()

    def export(
        self,
        entity: str,
        fmt: str,
        save_to: Path,
        **filters: Any,
    ) -> None:
        """Экспорт (`defects`/`schemes`/`daily-reports`) в xlsx/pdf."""
        params = {"format": fmt, **{k: v for k, v in filters.items() if v not in (None, "")}}
        endpoint = f"/export/{entity}"
        with self._client.stream(
            "GET", endpoint, headers=self._headers(), params=params, timeout=120.0
        ) as response:
            if response.status_code != 200:
                # Важно: у streaming-response body ещё не прочитан, поэтому
                # сначала вычитываем его явным вызовом, чтобы _extract_error
                # смог получить JSON/текст без httpx.ResponseNotRead.
                try:
                    response.read()
                except Exception:  # noqa: BLE001
                    pass
                raise ApiError(_extract_error(response))
            save_to.parent.mkdir(parents=True, exist_ok=True)
            with save_to.open("wb") as fh:
                for chunk in response.iter_bytes(1024 * 64):
                    fh.write(chunk)

    def export_summary(self) -> dict:
        """Сводка по модулям (admin)."""
        response = self._request("GET", "/export/summary")
        _ensure_ok(response)
        return response.json()


def _extract_error(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            detail = data.get("detail")
            if isinstance(detail, list) and detail:
                first = detail[0]
                if isinstance(first, dict):
                    loc = ".".join(str(x) for x in first.get("loc", []) if str(x) != "body")
                    msg = str(first.get("msg") or first.get("type") or "Validation error")
                    return f"{loc}: {msg}" if loc else msg
            if isinstance(detail, str):
                return detail
            message = data.get("message")
            if isinstance(message, str):
                return message
            return str(detail or message or response.text)
    except ValueError:
        pass
    return f"HTTP {response.status_code}: {response.text[:200]}"


def _ensure_ok(response: httpx.Response) -> None:
    if response.status_code >= 400:
        raise ApiError(_extract_error(response))
