"""Фрейм настроек: тема, язык, автозапуск."""
from __future__ import annotations

from typing import Any, Callable

import customtkinter as ctk

from src.ui.clipboard_bindings import enable_clipboard_bindings
from src.ui.theme import (
    ACCENT,
    ACCENT_HOVER,
    BG,
    BG_CARD,
    CORNER_RADIUS,
    FONT_FAMILY,
    FONT_SIZE_BODY,
    FONT_SIZE_HEADING,
    FONT_SIZE_SMALL,
    SUCCESS,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from src.utils.autostart import (
    disable_autostart,
    enable_autostart,
    is_autostart_enabled,
    is_windows,
)
from src.utils.i18n import t, translator
from src.utils.settings_store import get_settings, save_settings


class SettingsFrame(ctk.CTkFrame):
    """Настройки: тема, язык, автозапуск."""

    def __init__(self, master: Any, on_close: Callable[[], None]) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._on_close = on_close
        self._build_ui()

    def _build_ui(self) -> None:
        scroll = ctk.CTkScrollableFrame(self, fg_color=BG)
        scroll.pack(fill="both", expand=True, padx=24, pady=24)

        title = ctk.CTkLabel(
            scroll,
            text=t("settings.title"),
            font=(FONT_FAMILY, FONT_SIZE_HEADING + 2, "bold"),
            text_color=TEXT_PRIMARY,
        )
        title.pack(anchor="w", pady=(0, 16))

        card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        card.pack(fill="x", ipady=16, ipadx=16)
        settings = get_settings()

        row = 0
        ctk.CTkLabel(card, text=t("settings.theme"), font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY).grid(
            row=row, column=0, sticky="w", padx=16, pady=(16, 4)
        )
        row += 1
        self._theme_var = ctk.StringVar(value=settings.theme)
        theme_frame = ctk.CTkFrame(card, fg_color="transparent")
        theme_frame.grid(row=row, column=0, sticky="ew", padx=16)
        for idx, (key, label_key) in enumerate(
            (("dark", "settings.theme.dark"), ("light", "settings.theme.light"))
        ):
            ctk.CTkRadioButton(
                theme_frame, text=t(label_key), variable=self._theme_var, value=key
            ).grid(row=0, column=idx, padx=(0, 16), pady=4, sticky="w")

        row += 1
        ctk.CTkLabel(card, text=t("settings.language"), font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY).grid(
            row=row, column=0, sticky="w", padx=16, pady=(16, 4)
        )
        row += 1
        self._lang_var = ctk.StringVar(value=settings.language)
        lang_frame = ctk.CTkFrame(card, fg_color="transparent")
        lang_frame.grid(row=row, column=0, sticky="ew", padx=16)
        for idx, (key, label) in enumerate((("ru", "Русский"), ("en", "English"))):
            ctk.CTkRadioButton(lang_frame, text=label, variable=self._lang_var, value=key).grid(
                row=0, column=idx, padx=(0, 16), pady=4, sticky="w"
            )

        row += 1
        self._autostart_var = ctk.BooleanVar(value=is_autostart_enabled() if is_windows() else False)
        self._autostart_cb = ctk.CTkCheckBox(
            card, text=t("settings.autostart"), variable=self._autostart_var
        )
        if not is_windows():
            self._autostart_cb.configure(state="disabled")
        self._autostart_cb.grid(row=row, column=0, sticky="w", padx=16, pady=(20, 8))

        btns = ctk.CTkFrame(self, fg_color=BG)
        btns.pack(fill="x", padx=24, pady=(0, 16))

        ctk.CTkButton(
            btns,
            text=t("settings.back"),
            corner_radius=CORNER_RADIUS,
            height=38,
            fg_color=BG_CARD,
            hover_color="#3a3a3a",
            command=self._on_close,
        ).pack(side="left")

        ctk.CTkButton(
            btns,
            text=t("settings.save"),
            corner_radius=CORNER_RADIUS,
            height=38,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._save,
        ).pack(side="right")

        self._status = ctk.CTkLabel(self, text="", text_color=SUCCESS, font=(FONT_FAMILY, FONT_SIZE_SMALL))
        self._status.pack(pady=(0, 8))

        _ = enable_clipboard_bindings  # оставлено для единообразия импортов (поля ввода здесь нет)

    def _save(self) -> None:
        settings = get_settings()
        settings.theme = self._theme_var.get()
        settings.language = self._lang_var.get()
        translator.set_language(settings.language)  # type: ignore[arg-type]
        ctk.set_appearance_mode(settings.theme)
        if is_windows():
            if self._autostart_var.get():
                settings.autostart = enable_autostart()
            else:
                disable_autostart()
                settings.autostart = False
        save_settings()
        self._status.configure(text=t("settings.saved"))
        self.after(800, self._on_close)
