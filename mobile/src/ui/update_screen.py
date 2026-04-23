"""Экран обновления мобильного приложения."""
from __future__ import annotations

from typing import Any, Callable

from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDRaisedButton
from kivymd.uix.label import MDLabel
from kivymd.uix.progressbar import MDProgressBar
from kivymd.uix.screen import MDScreen
from kivymd.uix.toolbar import MDTopAppBar

from src.utils.i18n import t


class UpdateScreen(MDScreen):
    """Экран обновления APK с прогрессом и действиями пользователя."""

    def __init__(
        self,
        *,
        version: str,
        mandatory: bool,
        on_install_now: Callable[[], None],
        on_later: Callable[[], None] | None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name="update", **kwargs)
        self._version = version
        self._mandatory = mandatory
        self._on_install_now = on_install_now
        self._on_later = on_later
        self._build()

    def _build(self) -> None:
        root = MDBoxLayout(orientation="vertical")
        self.add_widget(root)

        left_actions = []
        if not self._mandatory and self._on_later is not None:
            left_actions = [["arrow-left", lambda _x: self._on_later()]]
        root.add_widget(
            MDTopAppBar(
                title=t("update.title"),
                left_action_items=left_actions,
            )
        )

        body = MDBoxLayout(
            orientation="vertical",
            padding=dp(16),
            spacing=dp(16),
        )
        root.add_widget(body)

        mandatory_text = t("update.mandatory") if self._mandatory else t("update.optional")
        body.add_widget(
            MDLabel(
                text=t("update.found").format(version=self._version),
                adaptive_height=True,
            )
        )
        body.add_widget(
            MDLabel(
                text=mandatory_text,
                adaptive_height=True,
                theme_text_color="Secondary",
            )
        )

        self._progress = MDProgressBar(value=0.0)
        body.add_widget(self._progress)
        self._status = MDLabel(
            text=t("update.waiting"),
            adaptive_height=True,
            theme_text_color="Secondary",
        )
        body.add_widget(self._status)

        actions = MDBoxLayout(
            orientation="horizontal",
            adaptive_height=True,
            spacing=dp(12),
        )
        body.add_widget(actions)
        self._install_btn = MDRaisedButton(
            text=t("update.install_now"),
            on_release=lambda *_: self._on_install_now(),
        )
        actions.add_widget(self._install_btn)
        self._later_btn = MDRaisedButton(
            text=t("update.later"),
            disabled=self._mandatory or self._on_later is None,
            on_release=lambda *_: self._on_later() if self._on_later is not None else None,
        )
        actions.add_widget(self._later_btn)

    def set_status(self, text: str) -> None:
        """Обновить текст состояния."""
        self._status.text = text

    def set_progress(self, progress: float, text: str | None = None) -> None:
        """Обновить прогресс загрузки APK."""
        value = max(0.0, min(progress, 1.0))
        self._progress.value = value * 100.0
        if text is not None:
            self._status.text = text

    def set_install_enabled(self, enabled: bool) -> None:
        """Разрешить/запретить кнопку установки."""
        self._install_btn.disabled = not enabled
