"""Экран входа (KivyMD)."""
from __future__ import annotations

import logging
import threading
from typing import Any

from kivy.clock import mainthread
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDFlatButton, MDRaisedButton
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.textfield import MDTextField

from src.utils.i18n import t
from src.utils.settings_store import get_settings, save_settings

_logger = logging.getLogger(__name__)


class LoginScreen(MDScreen):
    """Экран входа в SecureChat."""

    def __init__(self, on_success, **kwargs: Any) -> None:
        super().__init__(name="login", **kwargs)
        self._on_success = on_success
        self._busy = False
        self._build()

    def _build(self) -> None:
        layout = MDBoxLayout(
            orientation="vertical",
            padding=dp(24),
            spacing=dp(12),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
            size_hint=(0.92, None),
            adaptive_height=True,
        )
        self.add_widget(layout)

        layout.add_widget(MDLabel(text=t("login.title"), halign="center", font_style="H5", adaptive_height=True))

        settings = get_settings()
        self._server = MDTextField(
            hint_text=t("login.server_url"), text=settings.server_url, mode="rectangle"
        )
        layout.add_widget(self._server)

        self._login = MDTextField(hint_text=t("login.login"), text=settings.last_login, mode="rectangle")
        layout.add_widget(self._login)

        self._password = MDTextField(
            hint_text=t("login.password"),
            password=True,
            password_mask="\u2022",
            mode="rectangle",
        )
        layout.add_widget(self._password)

        row = MDBoxLayout(orientation="horizontal", size_hint_y=None, height=dp(36), spacing=dp(8))
        row.add_widget(
            MDFlatButton(
                text=t("password.show"),
                on_release=lambda *_: self._toggle_password(),
            )
        )
        layout.add_widget(row)

        self._submit = MDRaisedButton(
            text=t("login.submit"),
            size_hint_x=1,
            on_release=lambda *_: self._on_submit(),
        )
        layout.add_widget(self._submit)

        self._status = MDLabel(text="", halign="center", theme_text_color="Error", adaptive_height=True)
        layout.add_widget(self._status)

        footer = MDLabel(
            text=t("common.copyright"),
            halign="center",
            theme_text_color="Hint",
            font_style="Caption",
            adaptive_height=True,
        )
        layout.add_widget(footer)

    def _toggle_password(self) -> None:
        self._password.password = not self._password.password

    def _on_submit(self) -> None:
        if self._busy:
            return
        server = (self._server.text or "").strip().rstrip("/")
        login = (self._login.text or "").strip()
        password = self._password.text or ""
        if not server or not login or not password:
            self._set_status(t("common.error"))
            return
        self._busy = True
        self._submit.disabled = True
        self._set_status(t("login.connecting"), error=False)
        threading.Thread(
            target=self._do_login, args=(server, login, password), daemon=True
        ).start()

    def _do_login(self, server: str, login: str, password: str) -> None:
        from src.core.api_client import ApiClient, ApiError

        client = ApiClient(server)
        try:
            token_pair = client.login(login, password)
        except ApiError as exc:
            self._finish(error=str(exc))
            return
        except Exception as exc:
            _logger.exception("login failed")
            self._finish(error=str(exc))
            return
        settings = get_settings()
        settings.server_url = server
        settings.last_login = login
        settings.refresh_token = token_pair["refresh_token"]
        save_settings()
        self._finish(result=token_pair)

    @mainthread
    def _finish(self, *, result: dict | None = None, error: str | None = None) -> None:
        self._busy = False
        self._submit.disabled = False
        if error:
            self._set_status(f"{t('login.error')} {error}")
        elif result is not None:
            self._on_success(result)

    def _set_status(self, text: str, error: bool = True) -> None:
        self._status.text = text
        self._status.theme_text_color = "Error" if error else "Hint"
