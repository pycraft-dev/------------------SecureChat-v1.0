"""Фрейм входа в SecureChat."""
from __future__ import annotations

import logging
import threading
from typing import Any, Callable

import customtkinter as ctk

from src.ui.clipboard_bindings import enable_clipboard_bindings
from src.ui.theme import (
    ACCENT,
    ACCENT_HOVER,
    BG,
    BG_CARD,
    CORNER_RADIUS,
    DANGER,
    FONT_FAMILY,
    FONT_SIZE_BODY,
    FONT_SIZE_HEADING,
    FONT_SIZE_SMALL,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from src.utils.i18n import t
from src.utils.settings_store import get_settings, save_settings

_logger = logging.getLogger(__name__)


class LoginFrame(ctk.CTkFrame):
    """Экран входа — логин / пароль / адрес сервера."""

    def __init__(self, master: Any, on_success: Callable[[dict], None]) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._on_success = on_success
        self._password_visible = False
        self._busy = False

        self._build_ui()

    def _build_ui(self) -> None:
        scroll = ctk.CTkScrollableFrame(self, fg_color=BG)
        scroll.pack(fill="both", expand=True, padx=24, pady=24)

        card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        card.pack(fill="x", pady=12, ipady=16)
        card.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            card,
            text=t("login.title"),
            font=(FONT_FAMILY, FONT_SIZE_HEADING + 4, "bold"),
            text_color=TEXT_PRIMARY,
        )
        title.grid(row=0, column=0, padx=24, pady=(24, 16))

        settings = get_settings()

        self._lbl_server = ctk.CTkLabel(
            card, text=t("login.server_url"), font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY
        )
        self._lbl_server.grid(row=1, column=0, padx=24, pady=(8, 2), sticky="w")
        self._entry_server = ctk.CTkEntry(
            card, corner_radius=CORNER_RADIUS, font=(FONT_FAMILY, FONT_SIZE_BODY), height=36
        )
        self._entry_server.grid(row=2, column=0, padx=24, pady=2, sticky="ew")
        self._entry_server.insert(0, settings.server_url or t("login.saved_server"))
        enable_clipboard_bindings(self._entry_server)

        self._lbl_login = ctk.CTkLabel(
            card, text=t("login.login"), font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY
        )
        self._lbl_login.grid(row=3, column=0, padx=24, pady=(12, 2), sticky="w")
        self._entry_login = ctk.CTkEntry(
            card, corner_radius=CORNER_RADIUS, font=(FONT_FAMILY, FONT_SIZE_BODY), height=36
        )
        self._entry_login.grid(row=4, column=0, padx=24, pady=2, sticky="ew")
        if settings.last_login:
            self._entry_login.insert(0, settings.last_login)
        enable_clipboard_bindings(self._entry_login)

        self._lbl_password = ctk.CTkLabel(
            card, text=t("login.password"), font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY
        )
        self._lbl_password.grid(row=5, column=0, padx=24, pady=(12, 2), sticky="w")

        pw_row = ctk.CTkFrame(card, fg_color="transparent")
        pw_row.grid(row=6, column=0, padx=24, pady=2, sticky="ew")
        pw_row.grid_columnconfigure(0, weight=1)

        self._entry_password = ctk.CTkEntry(
            pw_row,
            corner_radius=CORNER_RADIUS,
            font=(FONT_FAMILY, FONT_SIZE_BODY),
            height=36,
            show="*",
        )
        self._entry_password.grid(row=0, column=0, sticky="ew")
        enable_clipboard_bindings(self._entry_password)
        self._entry_password.bind("<Return>", lambda _e: self._submit())

        self._btn_eye = ctk.CTkButton(
            pw_row,
            text="\U0001f441",
            width=36,
            height=36,
            corner_radius=CORNER_RADIUS,
            fg_color=BG,
            hover_color=BG_CARD,
            command=self._toggle_password,
        )
        self._btn_eye.grid(row=0, column=1, padx=(8, 0))

        self._btn_submit = ctk.CTkButton(
            card,
            text=t("login.submit"),
            corner_radius=CORNER_RADIUS,
            height=42,
            font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._submit,
        )
        self._btn_submit.grid(row=7, column=0, padx=24, pady=(20, 8), sticky="ew")

        self._btn_register = None  # MVP v2.0: публичная регистрация отключена

        self._status_label = ctk.CTkLabel(
            card, text="", font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=DANGER
        )
        self._status_label.grid(row=9, column=0, padx=24, pady=(4, 20), sticky="ew")

        ctk.CTkLabel(
            card,
            text="Учётные записи создаются администратором.",
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
            text_color=TEXT_SECONDARY,
        ).grid(row=8, column=0, padx=24, pady=(2, 4), sticky="w")

        footer = ctk.CTkLabel(
            scroll, text=t("common.copyright"), font=(FONT_FAMILY, FONT_SIZE_SMALL - 1), text_color=TEXT_SECONDARY
        )
        footer.pack(pady=(16, 4))

    def refresh_texts(self) -> None:
        """Обновить тексты после смены языка."""
        self._lbl_server.configure(text=t("login.server_url"))
        self._lbl_login.configure(text=t("login.login"))
        self._lbl_password.configure(text=t("login.password"))
        self._btn_submit.configure(text=t("login.submit"))

    def _toggle_password(self) -> None:
        self._password_visible = not self._password_visible
        self._entry_password.configure(show="" if self._password_visible else "*")
        self._btn_eye.configure(text="\U0001f648" if self._password_visible else "\U0001f441")

    def _submit(self) -> None:
        if self._busy:
            return
        server = self._entry_server.get().strip().rstrip("/")
        login = self._entry_login.get().strip()
        password = self._entry_password.get()
        if not server or not login or not password:
            self._set_status(t("common.error") + ": " + t("login.login") + " / " + t("login.password"))
            return
        self._busy = True
        self._btn_submit.configure(state="disabled")
        self._set_status(t("login.connecting"), color=TEXT_SECONDARY)

        thread = threading.Thread(
            target=self._perform_login, args=(server, login, password), daemon=True
        )
        thread.start()

    def _perform_login(self, server: str, login: str, password: str) -> None:
        from src.core.api_client import ApiClient, ApiError

        client = ApiClient(server)
        try:
            token_pair = client.login(login, password)
        except ApiError as exc:
            self.after(0, lambda: self._set_status(f"{t('login.error')} {exc}"))
            self.after(0, self._unlock)
            return
        except Exception as exc:
            _logger.exception("Неожиданная ошибка входа")
            self.after(0, lambda: self._set_status(f"{t('login.error')} {exc}"))
            self.after(0, self._unlock)
            return

        settings = get_settings()
        settings.server_url = server
        settings.last_login = login
        settings.refresh_token = token_pair["refresh_token"]
        save_settings()

        self.after(0, self._unlock)
        self.after(0, lambda: self._on_success(token_pair))

    def _unlock(self) -> None:
        self._busy = False
        self._btn_submit.configure(state="normal")

    def _set_status(self, text: str, color: str = DANGER) -> None:
        self._status_label.configure(text=text, text_color=color)
