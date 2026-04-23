"""Рендер одного сообщения в стиле Telegram."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.utils import get_color_from_hex
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel

from src.ui.telegram_theme import (
    BG_INCOMING,
    BG_OUTGOING,
    BG_REPLY,
    BUBBLE_MAX_WIDTH,
    BUBBLE_RADIUS,
    BUBBLE_RADIUS_GROUPED_LEFT,
    BUBBLE_RADIUS_GROUPED_RIGHT,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


def _fmt_time(iso_raw: str | None) -> str:
    if not iso_raw:
        return ""
    try:
        dt = datetime.fromisoformat(iso_raw.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%H:%M")
    except Exception:
        return ""


class MessageBubble(MDCard):
    """Карточка сообщения с поддержкой long press."""

    def __init__(
        self,
        *,
        message: dict,
        is_mine: bool,
        grouped_with_prev: bool,
        on_long_press: Callable[[dict], None],
        **kwargs,
    ) -> None:
        radius = BUBBLE_RADIUS
        if grouped_with_prev and is_mine:
            radius = BUBBLE_RADIUS_GROUPED_RIGHT
        elif grouped_with_prev:
            radius = BUBBLE_RADIUS_GROUPED_LEFT

        super().__init__(
            orientation="vertical",
            padding=dp(10),
            radius=radius,
            size_hint_x=BUBBLE_MAX_WIDTH,
            pos_hint={"right": 1} if is_mine else {"x": 0},
            md_bg_color=BG_OUTGOING if is_mine else BG_INCOMING,
            adaptive_height=True,
            **kwargs,
        )
        self.opacity = 0.0
        self._message = message
        self._long_press_event = None
        self._on_long_press = on_long_press

        reply_preview = message.get("reply_preview") or ""
        if reply_preview:
            reply_card = MDBoxLayout(
                orientation="vertical",
                adaptive_height=True,
                padding=(dp(8), dp(4), dp(8), dp(4)),
                md_bg_color=BG_REPLY,
            )
            reply_card.add_widget(
                MDLabel(
                    text="Ответ",
                    adaptive_height=True,
                    font_style="Caption",
                    theme_text_color="Custom",
                    text_color=TEXT_SECONDARY,
                )
            )
            reply_card.add_widget(
                MDLabel(
                    text=reply_preview,
                    adaptive_height=True,
                    theme_text_color="Custom",
                    text_color=TEXT_PRIMARY,
                )
            )
            self.add_widget(reply_card)

        self.add_widget(
            MDLabel(
                text=message.get("text", ""),
                adaptive_height=True,
                theme_text_color="Custom",
                text_color=TEXT_PRIMARY,
            )
        )

        if message.get("attached_file_id"):
            self.add_widget(
                MDLabel(
                    text=f"[font=Roboto]📎[/font] #{message['attached_file_id']}",
                    markup=True,
                    adaptive_height=True,
                    theme_text_color="Custom",
                    text_color=get_color_from_hex("#c7d7f7"),
                )
            )

        footer = MDBoxLayout(orientation="horizontal", adaptive_height=True)
        footer.add_widget(MDLabel(text="", adaptive_height=True))
        footer.add_widget(
            MDLabel(
                text=_fmt_time(message.get("created_at")),
                adaptive_height=True,
                theme_text_color="Custom",
                text_color=TEXT_MUTED,
                halign="right",
                font_style="Caption",
            )
        )
        self.add_widget(footer)

        Animation(opacity=1.0, d=0.14).start(self)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._long_press_event = Clock.schedule_once(lambda *_: self._emit_long_press(), 0.35)
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if self._long_press_event is not None:
            self._long_press_event.cancel()
            self._long_press_event = None
        return super().on_touch_up(touch)

    def _emit_long_press(self) -> None:
        self._long_press_event = None
        self._on_long_press(self._message)
