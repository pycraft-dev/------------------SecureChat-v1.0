"""REST-клиент mobile (requests) с retry и refresh-token."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import requests

_logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Ошибка API."""


class ApiClient:
    """Синхронный клиент на `requests` (вызываем из фоновых потоков Kivy)."""

    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._session = requests.Session()
        self._timeout = timeout
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self._retry_count = 3
        self._retry_delay = 0.7

    def close(self) -> None:
        """Закрыть сессию."""
        self._session.close()

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": "SecureChat-Mobile/1.0"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        url = self.base_url + path
        last_exc: Exception | None = None
        for attempt in range(1, self._retry_count + 1):
            try:
                response = self._session.request(
                    method, url, headers=self._headers(), timeout=self._timeout, **kwargs
                )
            except requests.RequestException as exc:
                last_exc = exc
                _logger.warning("HTTP %s %s: %s (попытка %s)", method, path, exc, attempt)
                time.sleep(self._retry_delay * attempt)
                continue
            if response.status_code == 401 and self.refresh_token and path != "/auth/refresh":
                if self._try_refresh():
                    continue
            return response
        raise ApiError(f"Сеть недоступна: {last_exc}")

    def _try_refresh(self) -> bool:
        if not self.refresh_token:
            return False
        try:
            response = self._session.post(
                self.base_url + "/auth/refresh",
                json={"refresh_token": self.refresh_token},
                timeout=10,
            )
        except requests.RequestException as exc:
            _logger.warning("refresh не удался: %s", exc)
            return False
        if response.status_code != 200:
            return False
        payload = response.json()
        self.access_token = payload.get("access_token")
        self.refresh_token = payload.get("refresh_token")
        return True

    def login(self, login: str, password: str) -> dict:
        """Войти."""
        response = self._request("POST", "/auth/login", json={"login": login, "password": password})
        if response.status_code != 200:
            raise ApiError(_err(response))
        payload = response.json()
        self.access_token = payload["access_token"]
        self.refresh_token = payload["refresh_token"]
        return payload

    def logout(self, refresh_token: str) -> None:
        """Отозвать refresh."""
        try:
            self._request("POST", "/auth/logout", json={"refresh_token": refresh_token})
        finally:
            self.access_token = None
            self.refresh_token = None

    def apply_tokens(self, access: str, refresh: str) -> None:
        """Восстановить токены."""
        self.access_token = access
        self.refresh_token = refresh

    def me(self) -> dict:
        """Текущий пользователь."""
        r = self._request("GET", "/users/me")
        _ok(r)
        return r.json()

    def list_users(self) -> list[dict]:
        """Список пользователей."""
        r = self._request("GET", "/users")
        _ok(r)
        return r.json()

    def get_current_android_release(self) -> dict | None:
        """Активный Android-релиз для проверки обновлений."""
        r = self._request("GET", "/updates/android/current")
        _ok(r)
        data = r.json()
        return data if isinstance(data, dict) else None

    def get_messages(self, peer_id: int, limit: int = 100) -> list[dict]:
        """История."""
        r = self._request("GET", "/messages", params={"peer_id": peer_id, "limit": limit})
        _ok(r)
        return r.json()

    def post_message(
        self,
        *,
        peer_id: int,
        text: str,
        attached_file_id: int | None = None,
        reply_to_message_id: int | None = None,
    ) -> dict:
        """Отправить сообщение."""
        payload: dict[str, Any] = {"recipient_id": peer_id, "text": text}
        if attached_file_id is not None:
            payload["attached_file_id"] = attached_file_id
        if reply_to_message_id is not None:
            payload["reply_to_message_id"] = reply_to_message_id
        r = self._request("POST", "/messages", json=payload)
        _ok(r)
        return r.json()

    def delete_message(self, message_id: int) -> None:
        """Удалить свое сообщение (soft delete)."""
        r = self._request("DELETE", f"/messages/{message_id}")
        if r.status_code not in (200, 204):
            _ok(r)

    def upload_file(self, path: Path, recipient_id: int | None = None) -> dict:
        """Загрузить файл."""
        data: dict[str, Any] = {}
        if recipient_id is not None:
            data["recipient_id"] = str(recipient_id)
        with path.open("rb") as fh:
            files = {"upload": (path.name, fh)}
            r = self._request("POST", "/files/upload", files=files, data=data)
        _ok(r)
        return r.json()

    def download_file(self, file_id: int, save_to: Path) -> None:
        """Скачать файл."""
        r = self._request("GET", f"/files/download/{file_id}", stream=True)
        _ok(r)
        save_to.parent.mkdir(parents=True, exist_ok=True)
        with save_to.open("wb") as fh:
            for chunk in r.iter_content(64 * 1024):
                fh.write(chunk)

    def file_info(self, file_id: int) -> dict:
        """Метаданные файла."""
        r = self._request("GET", f"/files/{file_id}")
        _ok(r)
        return r.json()

    # ------------------------------------------------------------------
    #  Производственные модули (MVP v2.0)
    # ------------------------------------------------------------------

    def list_defects(self, **filters: Any) -> list[dict]:
        """Список заявок по браку."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        r = self._request("GET", "/defects", params=params)
        _ok(r)
        return r.json()

    def create_defect(
        self,
        *,
        description: str,
        photo_file_id: int,
        workshop: str = "",
    ) -> dict:
        """Создать заявку по браку."""
        payload = {
            "description": description,
            "photo_file_id": photo_file_id,
            "workshop": workshop,
        }
        r = self._request("POST", "/defects", json=payload)
        _ok(r)
        return r.json()

    def update_defect(self, defect_id: int, **updates: Any) -> dict:
        """Обновить заявку."""
        payload = {k: v for k, v in updates.items() if v is not None}
        r = self._request("PATCH", f"/defects/{defect_id}", json=payload)
        _ok(r)
        return r.json()

    def list_schemes(self, **filters: Any) -> list[dict]:
        """Список правок схем."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        r = self._request("GET", "/schematics", params=params)
        _ok(r)
        return r.json()

    def list_daily_reports(self, **filters: Any) -> list[dict]:
        """Список ежедневных отчётов."""
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        r = self._request("GET", "/daily-reports", params=params)
        _ok(r)
        return r.json()

    def upsert_daily_report(self, *, report_date: str, tasks: list[dict]) -> dict:
        """Создать/обновить отчёт."""
        payload = {"report_date": report_date, "tasks": tasks}
        r = self._request("POST", "/daily-reports", json=payload)
        _ok(r)
        return r.json()

    def submit_daily_report(self, report_id: int) -> dict:
        """Отправить отчёт."""
        r = self._request("POST", f"/daily-reports/{report_id}/submit")
        _ok(r)
        return r.json()

    def export(
        self,
        entity: str,
        fmt: str,
        save_to: Path,
        **filters: Any,
    ) -> None:
        """Экспорт (`defects`/`schemes`/`daily-reports`) в файл."""
        params = {"format": fmt, **{k: v for k, v in filters.items() if v not in (None, "")}}
        url = self.base_url + f"/export/{entity}"
        with self._session.get(
            url, headers=self._headers(), params=params, timeout=120, stream=True
        ) as r:
            _ok(r)
            save_to.parent.mkdir(parents=True, exist_ok=True)
            with save_to.open("wb") as fh:
                for chunk in r.iter_content(64 * 1024):
                    fh.write(chunk)


def _err(response: requests.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            return str(data.get("detail") or data.get("message") or response.text)
    except ValueError:
        pass
    return f"HTTP {response.status_code}"


def _ok(response: requests.Response) -> None:
    if response.status_code >= 400:
        raise ApiError(_err(response))
