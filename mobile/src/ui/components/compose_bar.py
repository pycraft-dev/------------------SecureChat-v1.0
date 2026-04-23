"""Нижняя панель ввода сообщения в стиле Telegram."""
from __future__ import annotations

from typing import Callable

from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDIconButton
from kivymd.uix.textfield import MDTextField

from src.ui.telegram_theme import BG_SURFACE
from src.utils.i18n import t


class ComposeBar(MDBoxLayout):
    """Нижняя панель: attach, input, send/voice."""

    def __init__(
        self,
        *,
        on_attach: Callable[[], None],
        on_send: Callable[[], None],
        on_voice_toggle: Callable[[], None],
        **kwargs,
    ) -> None:
        super().__init__(
            orientation="horizontal",
            size_hint_y=None,
            height=dp(64),
            spacing=dp(6),
            padding=(dp(8), dp(8), dp(8), dp(8)),
            md_bg_color=BG_SURFACE,
            **kwargs,
        )
        self._on_send = on_send
        self._on_voice_toggle = on_voice_toggle

        self.attach_btn = MDIconButton(icon="paperclip", on_release=lambda *_: on_attach())
        self.add_widget(self.attach_btn)

        self.input = MDTextField(
            hint_text=t("main.type_message"),
            mode="rectangle",
            multiline=True,
            max_height=dp(120),
        )
        self.input.bind(text=lambda *_: self.refresh_action_icon())
        self.add_widget(self.input)

        self.action_btn = MDIconButton(icon="microphone", on_release=lambda *_: self._action())
        self.add_widget(self.action_btn)
        self.refresh_action_icon()

    def text(self) -> str:
        """Текущий текст поля ввода."""
        return (self.input.text or "").strip()

    def clear_text(self) -> None:
        """Очистить поле ввода."""
        self.input.text = ""
        self.refresh_action_icon()

    def refresh_action_icon(self, *_args) -> None:
        """Переключить иконку voice/send по содержимому поля."""
        self.action_btn.icon = "send" if self.text() else "microphone"

    def _action(self) -> None:
        if self.text():
            self._on_send()
            return
        self._on_voice_toggle()
