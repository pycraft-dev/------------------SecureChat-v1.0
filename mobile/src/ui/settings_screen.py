"""Экран настроек (mobile)."""
from __future__ import annotations

from typing import Any, Callable

from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDRaisedButton
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.selectioncontrol import MDSwitch
from kivymd.uix.toolbar import MDTopAppBar

from src.utils.i18n import t, translator
from src.utils.settings_store import get_settings, save_settings


class SettingsScreen(MDScreen):
    """Настройки: тема, язык."""

    def __init__(self, on_close: Callable[[], None], **kwargs: Any) -> None:
        super().__init__(name="settings", **kwargs)
        self._on_close = on_close
        self._build()

    def _build(self) -> None:
        root = MDBoxLayout(orientation="vertical")
        self.add_widget(root)
        root.add_widget(
            MDTopAppBar(
                title=t("settings.title"),
                left_action_items=[["arrow-left", lambda _x: self._on_close()]],
            )
        )

        body = MDBoxLayout(orientation="vertical", padding=dp(16), spacing=dp(16), adaptive_height=True)
        root.add_widget(body)

        settings = get_settings()

        body.add_widget(MDLabel(text=t("settings.theme"), adaptive_height=True))
        theme_row = MDBoxLayout(orientation="horizontal", adaptive_height=True, spacing=dp(12))
        body.add_widget(theme_row)
        theme_row.add_widget(MDLabel(text=t("settings.theme.dark") + " / " + t("settings.theme.light"), adaptive_height=True))
        self._theme_switch = MDSwitch(active=(settings.theme == "Dark"))
        theme_row.add_widget(self._theme_switch)

        body.add_widget(MDLabel(text=t("settings.language"), adaptive_height=True))
        lang_row = MDBoxLayout(orientation="horizontal", adaptive_height=True, spacing=dp(12))
        body.add_widget(lang_row)
        lang_row.add_widget(MDLabel(text="RU / EN", adaptive_height=True))
        self._lang_switch = MDSwitch(active=(settings.language == "en"))
        lang_row.add_widget(self._lang_switch)

        body.add_widget(
            MDRaisedButton(
                text=t("settings.save"),
                size_hint_x=1,
                on_release=lambda *_: self._save(),
            )
        )

        body.add_widget(
            MDLabel(
                text=t("common.copyright"),
                halign="center",
                theme_text_color="Hint",
                font_style="Caption",
                adaptive_height=True,
            )
        )

    def _save(self) -> None:
        settings = get_settings()
        settings.theme = "Dark" if self._theme_switch.active else "Light"
        settings.language = "en" if self._lang_switch.active else "ru"
        translator.set_language(settings.language)  # type: ignore[arg-type]
        save_settings()
        self._on_close()
