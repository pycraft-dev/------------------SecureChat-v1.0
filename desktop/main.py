"""Точка входа desktop-клиента SecureChat (CustomTkinter)."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import customtkinter as ctk
from PIL import Image

from src import __version__ as APP_VERSION
from src.core.updater import check_and_prepare_mandatory_update
from src.ui.login_frame import LoginFrame
from src.ui.main_frame import MainFrame
from src.ui.admin_frame import AdminFrame
from src.ui.production_frame import ProductionFrame
from src.ui.settings_frame import SettingsFrame
from src.ui.theme import BG
from src.utils.i18n import t, translator
from src.utils.paths import app_data_dir, resource_path
from src.utils.settings_store import get_settings

_logger = logging.getLogger("securechat.desktop")


def _configure_logging() -> None:
    logs_dir = app_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    handler = logging.handlers.RotatingFileHandler(
        logs_dir / "desktop.log", maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(formatter)
    root.addHandler(handler)
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)


class SecureChatApp(ctk.CTk):
    """Главное окно SecureChat (single-window, без модальных диалогов)."""

    def __init__(self) -> None:
        super().__init__()
        settings = get_settings()
        translator.set_language(settings.language)  # type: ignore[arg-type]

        ctk.set_appearance_mode(settings.theme)
        ctk.set_default_color_theme("blue")

        self.title(t("app.title"))
        self.geometry("1100x720")
        self.minsize(800, 560)
        self.resizable(True, True)
        self.configure(fg_color=BG)

        self._set_window_icon()

        self._current_frame: ctk.CTkFrame | None = None
        self._loading_label: ctk.CTkLabel | None = None
        self._loading_progress: ctk.CTkProgressBar | None = None
        self._api = None
        self._user = None
        self._update_loop_started = False
        self._update_check_running = False
        self.after(50, self._startup_auth)

    def _set_window_icon(self) -> None:
        """Установить иконку окна через .iconbitmap (Windows) + CTkImage."""
        icon_path = resource_path("assets", "icon.ico")
        try:
            if icon_path.exists():
                self.iconbitmap(default=str(icon_path))
        except Exception as exc:
            _logger.warning("Не удалось установить iconbitmap: %s", exc)

        try:
            if icon_path.exists():
                image = Image.open(icon_path)
                ctk_img = ctk.CTkImage(light_image=image, dark_image=image, size=(32, 32))
                self._icon_ref = ctk_img
        except Exception as exc:
            _logger.warning("Не удалось подготовить CTkImage иконки: %s", exc)

    def _clear_frame(self) -> None:
        if self._current_frame is not None:
            try:
                self._current_frame.destroy()
            except Exception as exc:  # noqa: BLE001
                # CustomTkinter иногда ругается на полу-созданные дочерние виджеты
                # при рекурсивном destroy — сносим принудительно через tkinter.
                _logger.warning("destroy current_frame: %s", exc)
                try:
                    import tkinter as _tk

                    _tk.Frame.destroy(self._current_frame)
                except Exception as inner:  # noqa: BLE001
                    _logger.warning("fallback destroy failed: %s", inner)
            self._current_frame = None

    def _show_login(self) -> None:
        self._clear_frame()
        frame = LoginFrame(self, on_success=self._on_login_success)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

    def _startup_auth(self) -> None:
        """Восстановить сессию по refresh_token без блокировки интерфейса."""
        self._show_loading("Проверка подключения к серверу...")
        threading.Thread(target=self._startup_auth_worker, daemon=True).start()

    def _startup_auth_worker(self) -> None:
        """Фоновая проверка refresh-токена на старте приложения."""
        from src.core.api_client import ApiClient, ApiError

        settings = get_settings()
        if not settings.refresh_token or not settings.server_url:
            self.after(0, self._show_login)
            return
        client = ApiClient(settings.server_url)
        try:
            token_pair = client.login_with_refresh(settings.refresh_token)
        except ApiError as exc:
            _logger.info("Автовход не выполнен: %s", exc)
            settings.refresh_token = ""
            settings.save()
            client.close()
            self.after(0, self._show_login)
            return
        except Exception as exc:
            _logger.warning("Ошибка автовхода: %s", exc)
            settings.refresh_token = ""
            settings.save()
            client.close()
            self.after(0, self._show_login)
            return

        settings.refresh_token = token_pair["refresh_token"]
        settings.last_login = token_pair.get("user", {}).get("login", settings.last_login)
        settings.save()
        self._api = client
        self._api.apply_tokens(token_pair["access_token"], token_pair["refresh_token"])
        self._user = token_pair["user"]
        self.after(0, self._show_main)

    def _show_loading(self, text: str) -> None:
        """Показать экран загрузки при сетевых действиях на старте."""
        self._clear_frame()
        frame = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        frame.pack(fill="both", expand=True)
        card = ctk.CTkFrame(frame, corner_radius=12)
        card.place(relx=0.5, rely=0.5, anchor="center")
        label = ctk.CTkLabel(
            card,
            text=text,
            font=("Segoe UI", 14, "bold"),
            text_color="#f3f4f6",
        )
        label.pack(padx=24, pady=(20, 10))
        progress = ctk.CTkProgressBar(card, mode="indeterminate", width=320)
        progress.pack(padx=24, pady=(0, 20))
        progress.start()
        self._loading_label = label
        self._loading_progress = progress
        self._current_frame = frame

    def _on_login_success(self, token_pair: dict) -> None:
        from src.core.api_client import ApiClient

        settings = get_settings()
        self._api = ApiClient(settings.server_url)
        self._api.apply_tokens(token_pair["access_token"], token_pair["refresh_token"])
        self._user = token_pair["user"]
        self._show_main()

    def _show_main(self) -> None:
        self._clear_frame()
        assert self._api is not None and self._user is not None
        frame = MainFrame(
            self, api=self._api, current_user=self._user,
            on_logout=self._handle_logout,
            on_settings=self._show_settings,
            on_admin=self._show_admin,
            on_production=self._show_production,
        )
        frame.pack(fill="both", expand=True)
        self._current_frame = frame
        self._start_update_check()

    def _start_update_check(self) -> None:
        """Проверить обязательное обновление в фоне после входа."""
        if self._update_loop_started:
            return
        self._update_loop_started = True
        self.after(1200, self._run_update_check_once)

    def _run_update_check_once(self) -> None:
        """Один цикл проверки обновления с последующим планированием нового цикла."""
        if self._update_check_running:
            self.after(10 * 60 * 1000, self._run_update_check_once)
            return
        if self._api is None:
            self.after(10 * 60 * 1000, self._run_update_check_once)
            return
        self._update_check_running = True

        def worker() -> None:
            try:
                assert self._api is not None
                should_exit, message = check_and_prepare_mandatory_update(
                    self._api,
                    current_version=APP_VERSION,
                )
                if should_exit:
                    _logger.info(message)
                    self.after(0, self._shutdown_for_update)
                    return
                _logger.info("Проверка обновлений: %s", message)
            finally:
                self._update_check_running = False
                self.after(10 * 60 * 1000, self._run_update_check_once)

        threading.Thread(target=worker, daemon=True).start()

    def _shutdown_for_update(self) -> None:
        """Завершить текущий процесс после подготовки обновления."""
        try:
            self.destroy()
        finally:
            os._exit(0)

    def _show_production(self) -> None:
        """Показать экран производственных модулей."""
        self._clear_frame()
        assert self._api is not None and self._user is not None
        frame = ProductionFrame(
            self,
            api=self._api,
            current_user=self._user,
            on_close=self._show_main,
        )
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

    def _show_admin(self) -> None:
        self._clear_frame()
        assert self._api is not None and self._user is not None
        if self._user.get("role") != "admin":
            self._show_main()
            return
        frame = AdminFrame(self, api=self._api, on_close=self._show_main)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

    def _show_settings(self) -> None:
        self._clear_frame()
        frame = SettingsFrame(self, on_close=self._show_main)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

    def _handle_logout(self) -> None:
        if self._api is not None:
            self._api.close()
        self._api = None
        self._user = None
        self._show_login()


def main() -> None:
    """Запуск приложения."""
    _configure_logging()
    try:
        app = SecureChatApp()
        app.mainloop()
    except Exception:
        _logger.exception("Критическая ошибка приложения")
        raise


if __name__ == "__main__":
    main()
