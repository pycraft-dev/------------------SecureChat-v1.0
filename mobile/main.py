"""Точка входа mobile-клиента SecureChat (Kivy + KivyMD)."""
from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import webbrowser
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from kivy.clock import mainthread  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.uix.screenmanager import SlideTransition  # noqa: E402
from kivymd.app import MDApp  # noqa: E402
from kivymd.uix.screenmanager import MDScreenManager  # noqa: E402

from src import __version__ as APP_VERSION  # noqa: E402
from src.core.updater import (  # noqa: E402
    AndroidUpdateDecision,
    check_android_release_update,
    launch_android_apk_installer,
    prepare_android_apk_update,
)
from src.ui.chat_list_screen import ChatListScreen  # noqa: E402
from src.ui.chat_screen import ChatScreen  # noqa: E402
from src.ui.login_screen import LoginScreen  # noqa: E402
from src.ui.production_screen import ProductionScreen  # noqa: E402
from src.ui.settings_screen import SettingsScreen  # noqa: E402
from src.ui.update_screen import UpdateScreen  # noqa: E402
from src.utils.i18n import translator  # noqa: E402
from src.utils.paths import app_data_dir  # noqa: E402
from src.utils.settings_store import get_settings, save_settings  # noqa: E402

_logger = logging.getLogger("securechat.mobile")


def _configure_logging() -> None:
    logs_dir = app_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    handler = logging.handlers.RotatingFileHandler(
        logs_dir / "mobile.log", maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(formatter)
    root.addHandler(handler)


class SecureChatMobileApp(MDApp):
    """Главный класс mobile-приложения."""

    def build(self):
        """Собрать UI."""
        _configure_logging()
        settings = get_settings()
        translator.set_language(settings.language)  # type: ignore[arg-type]

        self.title = "SecureChat"
        self.theme_cls.theme_style = settings.theme if settings.theme in ("Dark", "Light") else "Dark"
        self.theme_cls.primary_palette = "Blue"

        self._api = None
        self._user = None
        self._ws = None
        self._unread_by_peer: dict[int, int] = {}
        self._preview_by_peer: dict[int, dict] = {}
        self._update_check_running = False
        self._update_install_running = False
        self._pending_android_update: AndroidUpdateDecision | None = None

        Window.softinput_mode = "below_target"

        self._sm = MDScreenManager()
        self._sm.transition = SlideTransition(duration=0.16)
        self._sm.add_widget(LoginScreen(on_success=self._on_login_success))
        return self._sm

    def on_stop(self) -> None:
        """Корректно закрыть WebSocket при выходе."""
        if self._ws is not None:
            self._ws.stop()
        if self._api is not None:
            self._api.close()

    def _on_login_success(self, token_pair: dict) -> None:
        from src.core.api_client import ApiClient
        from src.core.ws_client import WebSocketClient

        settings = get_settings()
        self._api = ApiClient(settings.server_url)
        self._api.apply_tokens(token_pair["access_token"], token_pair["refresh_token"])
        self._user = token_pair["user"]

        self._ws = WebSocketClient(
            self._api.base_url, self._api.access_token, self._on_ws_event
        )
        self._ws.start()

        self._show_chat_list()
        self._start_update_check()

    def _start_update_check(self) -> None:
        """Запустить фоновую проверку Android-обновления."""
        if self._update_check_running or self._api is None:
            return
        self._update_check_running = True
        threading.Thread(target=self._run_update_check_once, daemon=True).start()

    def _run_update_check_once(self) -> None:
        """Проверить обновление и уведомить пользователя без блокировки UI."""
        try:
            assert self._api is not None
            release = self._api.get_current_android_release()
            decision = check_android_release_update(current_version=APP_VERSION, release=release)
            if not decision.needs_update:
                _logger.info("Проверка Android-обновлений: %s", decision.reason)
                return
            _logger.info("Доступно Android-обновление v%s", decision.remote_version)
            self._pending_android_update = decision
            self._show_update_screen(decision)
            self._notify_update_available(
                version=decision.remote_version,
                mandatory=decision.is_mandatory,
                url=decision.download_url,
            )
        except Exception as exc:  # noqa: BLE001
            _logger.warning("Проверка Android-обновления завершилась с ошибкой: %s", exc)
        finally:
            self._update_check_running = False

    def _show_chat_list(self) -> None:
        self._remove_screen("chat_list")
        self._remove_screen("chat")
        self._remove_screen("settings")
        self._remove_screen("production")
        self._remove_screen("update")
        screen = ChatListScreen(
            api=self._api,
            current_user=self._user,
            on_select=self._open_chat,
            on_settings=self._show_settings,
            on_logout=self._logout,
            on_production=self._show_production,
            get_unread=lambda peer_id: int(self._unread_by_peer.get(int(peer_id), 0)),
            mark_read=self._mark_read,
        )
        self._sm.add_widget(screen)
        self._sm.current = "chat_list"

    def _show_production(self) -> None:
        """Показать экран производственных модулей."""
        self._remove_screen("production")
        screen = ProductionScreen(
            api=self._api,
            current_user=self._user,
            on_close=lambda: setattr(self._sm, "current", "chat_list"),
        )
        self._sm.add_widget(screen)
        self._sm.current = "production"

    def _open_chat(self, peer: dict) -> None:
        self._remove_screen("chat")
        screen = ChatScreen(
            api=self._api,
            current_user=self._user,
            peer=peer,
            on_back=lambda: setattr(self._sm, "current", "chat_list"),
            on_preview_changed=self._update_preview,
        )
        self._current_chat_screen = screen
        self._mark_read(int(peer.get("id") or 0))
        self._sm.add_widget(screen)
        self._sm.current = "chat"

    def _show_settings(self) -> None:
        self._remove_screen("settings")
        screen = SettingsScreen(on_close=lambda: setattr(self._sm, "current", "chat_list"))
        self._sm.add_widget(screen)
        self._sm.current = "settings"

    def _remove_screen(self, name: str) -> None:
        if self._sm.has_screen(name):
            self._sm.remove_widget(self._sm.get_screen(name))

    def _logout(self) -> None:
        try:
            settings = get_settings()
            if settings.refresh_token and self._api is not None:
                self._api.logout(settings.refresh_token)
            settings.refresh_token = ""
            save_settings()
        except Exception as exc:
            _logger.warning("logout error: %s", exc)
        if self._ws is not None:
            self._ws.stop()
        if self._api is not None:
            self._api.close()
        self._api = None
        self._user = None
        self._ws = None
        self._remove_screen("chat_list")
        self._remove_screen("chat")
        self._remove_screen("settings")
        self._remove_screen("update")
        if not self._sm.has_screen("login"):
            self._sm.add_widget(LoginScreen(on_success=self._on_login_success))
        self._sm.current = "login"

    @mainthread
    def _show_update_screen(self, decision: AndroidUpdateDecision) -> None:
        """Показать отдельный экран обновления APK."""
        self._remove_screen("update")
        screen = UpdateScreen(
            version=decision.remote_version,
            mandatory=decision.is_mandatory,
            on_install_now=self._start_android_update_install,
            on_later=None if decision.is_mandatory else self._close_optional_update_screen,
        )
        self._sm.add_widget(screen)
        self._sm.current = "update"

    def _start_android_update_install(self) -> None:
        """Скачать APK, проверить SHA256 и открыть системный установщик."""
        if self._update_install_running:
            return
        if self._pending_android_update is None or self._api is None:
            return
        self._update_install_running = True
        self._set_update_install_enabled(False)
        self._set_update_status("Подготовка загрузки APK...")

        decision = self._pending_android_update

        def worker() -> None:
            try:
                apk_path = prepare_android_apk_update(
                    api=self._api,
                    decision=decision,
                    progress_callback=self._set_update_progress,
                )
                self._set_update_status("Открытие установщика Android...")
                launch_android_apk_installer(apk_path)
                self._set_update_progress(1.0, "Установщик открыт. Подтвердите установку.")
            except Exception as exc:  # noqa: BLE001
                _logger.warning("Установка Android-обновления не выполнена: %s", exc)
                self._set_update_status(f"Ошибка установки: {exc}")
                try:
                    webbrowser.open(decision.download_url)
                    self._set_update_status("Открыта ссылка на APK. Установите вручную.")
                except Exception as inner_exc:  # noqa: BLE001
                    _logger.warning("Не удалось открыть ссылку fallback: %s", inner_exc)
            finally:
                self._update_install_running = False
                self._set_update_install_enabled(True)

        threading.Thread(target=worker, daemon=True).start()

    def _close_optional_update_screen(self) -> None:
        """Закрыть экран необязательного обновления и вернуться в чат."""
        if self._pending_android_update and self._pending_android_update.is_mandatory:
            return
        self._remove_screen("update")
        if self._sm.has_screen("chat_list"):
            self._sm.current = "chat_list"
        else:
            self._show_chat_list()

    @mainthread
    def _set_update_progress(self, progress: float, text: str) -> None:
        """Обновить прогресс загрузки APK на экране update."""
        if not self._sm.has_screen("update"):
            return
        screen = self._sm.get_screen("update")
        screen.set_progress(progress, text)

    @mainthread
    def _set_update_status(self, text: str) -> None:
        """Обновить статус установки на экране update."""
        if not self._sm.has_screen("update"):
            return
        screen = self._sm.get_screen("update")
        screen.set_status(text)

    @mainthread
    def _set_update_install_enabled(self, enabled: bool) -> None:
        """Включить/выключить кнопку установки на экране update."""
        if not self._sm.has_screen("update"):
            return
        screen = self._sm.get_screen("update")
        screen.set_install_enabled(enabled)

    def _on_ws_event(self, event: dict) -> None:
        etype = event.get("type")
        data = event.get("data") or {}
        if etype == "message":
            sender = int(data.get("sender_id", 0) or 0)
            recipient = int(data.get("recipient_id", 0) or 0)
            me_id = int(self._user.get("id") or 0) if self._user else 0
            peer_id = recipient if sender == me_id else sender
            if sender and sender != int(self._user.get("id") or 0):
                current_peer = self._current_peer_id()
                if self._sm.current == "chat" and current_peer == sender:
                    self._mark_read(sender)
                else:
                    self._unread_by_peer[sender] = int(self._unread_by_peer.get(sender, 0)) + 1
            self._update_preview(peer_id, data)
            self._emit_preview_to_list(peer_id, data)
            screen = getattr(self, "_current_chat_screen", None)
            if screen is not None and self._sm.current == "chat":
                try:
                    screen.handle_ws_event(event)
                except Exception as exc:
                    _logger.warning("ws dispatch failed: %s", exc)
            self._notify_incoming(data)

    def _notify_incoming(self, message: dict) -> None:
        """Локальное уведомление о новом сообщении (без Firebase)."""
        try:
            from plyer import notification  # type: ignore

            notification.notify(
                title="SecureChat",
                message=(message.get("text") or "")[:120],
                app_name="SecureChat",
                timeout=5,
            )
        except Exception:
            pass

    def _notify_update_available(self, *, version: str, mandatory: bool, url: str) -> None:
        """Показать локальное уведомление о новой версии приложения."""
        importance = "обязательное" if mandatory else "доступное"
        text = f"Найдено {importance} обновление v{version}. {url}"
        try:
            from plyer import notification  # type: ignore

            notification.notify(
                title="SecureChat Update",
                message=text[:180],
                app_name="SecureChat",
                timeout=8,
            )
        except Exception as exc:  # noqa: BLE001
            _logger.debug("update notification failed: %s", exc)

    def _update_preview(self, peer_id: int, message: dict) -> None:
        if peer_id <= 0:
            return
        self._preview_by_peer[peer_id] = message

    def _emit_preview_to_list(self, peer_id: int, message: dict) -> None:
        if not self._sm.has_screen("chat_list"):
            return
        try:
            chat_list = self._sm.get_screen("chat_list")
            chat_list.ingest_message_preview(peer_id, message)
        except Exception as exc:
            _logger.debug("chat_list preview update failed: %s", exc)

    def _mark_read(self, peer_id: int) -> None:
        if peer_id <= 0:
            return
        self._unread_by_peer[peer_id] = 0
        if self._sm.has_screen("chat_list"):
            try:
                chat_list = self._sm.get_screen("chat_list")
                chat_list._render()  # noqa: SLF001
            except Exception:
                pass

    def _current_peer_id(self) -> int | None:
        screen = getattr(self, "_current_chat_screen", None)
        if screen is None:
            return None
        try:
            return int(screen._peer.get("id") or 0)  # noqa: SLF001
        except Exception:
            return None


def main() -> None:
    """Запуск mobile-приложения."""
    try:
        SecureChatMobileApp().run()
    except Exception:
        _logger.exception("critical error")
        raise


if __name__ == "__main__":
    main()
