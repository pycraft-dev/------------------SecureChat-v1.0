"""Экран переписки (Telegram-подобный, KivyMD)."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from kivy.clock import Clock, mainthread
from kivy.core.clipboard import Clipboard
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.dialog import MDDialog
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView

from src.core.api_client import ApiClient, ApiError
from src.core.cache import MessageCache
from src.ui.components.chat_header import build_chat_header
from src.ui.components.compose_bar import ComposeBar
from src.ui.components.message_actions_sheet import MessageActionsSheet
from src.ui.components.message_bubble import MessageBubble
from src.ui.telegram_theme import BG_APP, BG_REPLY, PADDING_CHAT, SPACING_MESSAGES, TEXT_SECONDARY

_logger = logging.getLogger(__name__)


class ChatScreen(MDScreen):
    """Переписка с конкретным пользователем."""

    def __init__(
        self,
        api: ApiClient,
        current_user: dict,
        peer: dict,
        on_back: Callable[[], None],
        on_preview_changed: Callable[[int, dict], None] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name="chat", **kwargs)
        self.md_bg_color = BG_APP
        self._api = api
        self._me = current_user
        self._peer = peer
        self._on_back = on_back
        self._on_preview_changed = on_preview_changed
        self._cache = MessageCache()
        self._messages: list[dict] = []
        self._reply_to: dict | None = None
        self._voice_recording = False
        self._voice_started_at = 0.0
        self._voice_tick = None
        self._reply_label: MDLabel | None = None
        self._hint_label: MDLabel | None = None
        self._build()
        self._load_history()

    def _build(self) -> None:
        root = MDBoxLayout(orientation="vertical")
        self.add_widget(root)

        peer_name = self._peer.get("display_name") or self._peer.get("login") or ""
        status_text = "в сети" if self._peer.get("status") == "online" else "не в сети"
        root.add_widget(
            build_chat_header(
                title=peer_name,
                subtitle=status_text,
                on_back=self._on_back,
                on_info=self._show_chat_info,
            )
        )

        self._scroll = MDScrollView()
        self._messages_box = MDBoxLayout(
            orientation="vertical",
            padding=(PADDING_CHAT, dp(8), PADDING_CHAT, dp(8)),
            spacing=SPACING_MESSAGES,
            adaptive_height=True,
            size_hint_y=None,
        )
        self._messages_box.bind(minimum_height=self._messages_box.setter("height"))
        self._scroll.add_widget(self._messages_box)
        root.add_widget(self._scroll)

        self._reply_bar = MDBoxLayout(
            orientation="horizontal",
            adaptive_height=True,
            padding=(dp(10), dp(6), dp(10), dp(6)),
            spacing=dp(8),
            md_bg_color=BG_REPLY,
        )
        self._reply_label = MDLabel(
            text="",
            adaptive_height=True,
            theme_text_color="Custom",
            text_color=TEXT_SECONDARY,
        )
        self._reply_bar.add_widget(self._reply_label)
        self._reply_bar.opacity = 0
        root.add_widget(self._reply_bar)

        self._compose = ComposeBar(
            on_attach=self._attach_file,
            on_send=self._send,
            on_voice_toggle=self._toggle_voice_recording,
        )
        root.add_widget(self._compose)
        self._hint_label = MDLabel(
            text="",
            adaptive_height=True,
            halign="center",
            theme_text_color="Custom",
            text_color=TEXT_SECONDARY,
            size_hint_y=None,
            height=dp(22),
        )
        root.add_widget(self._hint_label)

    def _show_chat_info(self) -> None:
        text = f"Собеседник: {self._peer.get('display_name') or self._peer.get('login')}"
        MDDialog(title="Информация", text=text).open()

    def _load_history(self) -> None:
        cached = self._cache.load(self._me["id"], self._peer["id"])
        if cached:
            self._render_batched(cached)

        def worker() -> None:
            try:
                messages = self._api.get_messages(self._peer["id"])
            except ApiError as exc:
                _logger.warning("get_messages: %s", exc)
                return
            self._cache.replace_conversation(self._me["id"], self._peer["id"], messages)
            self._render_main(messages)

        threading.Thread(target=worker, daemon=True).start()

    @mainthread
    def _render_main(self, messages: list[dict]) -> None:
        self._render_batched(messages)

    def _render_batched(self, messages: list[dict]) -> None:
        self._messages = messages[:]
        self._messages_box.clear_widgets()
        chunk_size = 24

        def draw_chunk(start_index: int) -> None:
            chunk = messages[start_index:start_index + chunk_size]
            for idx, message in enumerate(chunk, start=start_index):
                self._append_widget(message, idx)
            next_index = start_index + chunk_size
            if next_index < len(messages):
                Clock.schedule_once(lambda *_: draw_chunk(next_index), 0.01)
            else:
                self._scroll_to_bottom()

        draw_chunk(0)

    def _append_widget(self, message: dict, index: int | None = None) -> None:
        if index is None:
            index = len(self._messages)
        grouped = False
        if index > 0 and index <= len(self._messages) - 1:
            prev = self._messages[index - 1]
            same_sender = prev.get("sender_id") == message.get("sender_id")
            grouped = same_sender and _within_group_window(prev.get("created_at"), message.get("created_at"))
        bubble = MessageBubble(
            message=message,
            is_mine=message.get("sender_id") == self._me["id"],
            grouped_with_prev=grouped,
            on_long_press=self._on_message_long_press,
        )
        self._messages_box.add_widget(bubble)

    def _send(self) -> None:
        text = self._compose.text()
        if not text:
            return
        self._compose.clear_text()
        reply_to_message_id = int(self._reply_to["id"]) if self._reply_to else None

        def worker() -> None:
            try:
                msg = self._api.post_message(
                    peer_id=self._peer["id"],
                    text=text,
                    reply_to_message_id=reply_to_message_id,
                )
            except ApiError as exc:
                _logger.warning("send failed: %s", exc)
                return
            if self._reply_to:
                msg["reply_preview"] = _short_text(self._reply_to.get("text", ""))
            self._cache.append(self._me["id"], self._peer["id"], msg)
            self._append_main(msg)
            self._clear_reply()

        threading.Thread(target=worker, daemon=True).start()

    def _attach_file(self) -> None:
        """Выбор вложения через action-sheet."""
        dialog = MDDialog(
            title="Вложение",
            text="Выберите тип вложения",
            buttons=[],
        )
        from kivymd.uix.button import MDFlatButton

        dialog.buttons = [
            MDFlatButton(text="Файл", on_release=lambda *_: self._choose_file(dialog)),
            MDFlatButton(text="Фото", on_release=lambda *_: self._choose_file(dialog)),
            MDFlatButton(text="Отмена", on_release=lambda *_: dialog.dismiss()),
        ]
        dialog.open()

    def _choose_file(self, dialog: MDDialog) -> None:
        dialog.dismiss()
        try:
            from plyer import filechooser  # type: ignore

            def on_selected(paths: list[str]) -> None:
                if not paths:
                    return
                path = Path(paths[0])

                def worker() -> None:
                    try:
                        record = self._api.upload_file(path, recipient_id=self._peer["id"])
                        msg = self._api.post_message(
                            peer_id=self._peer["id"],
                            text=path.name,
                            attached_file_id=record["id"],
                            reply_to_message_id=int(self._reply_to["id"]) if self._reply_to else None,
                        )
                    except ApiError as exc:
                        _logger.warning("upload failed: %s", exc)
                        return
                    if self._reply_to:
                        msg["reply_preview"] = _short_text(self._reply_to.get("text", ""))
                    self._cache.append(self._me["id"], self._peer["id"], msg)
                    self._append_main(msg)
                    self._clear_reply()

                threading.Thread(target=worker, daemon=True).start()

            filechooser.open_file(on_selection=on_selected)
        except Exception as exc:
            _logger.warning("filechooser failed: %s", exc)

    def _toggle_voice_recording(self) -> None:
        """Упрощённая voice UX (запись-таймер и отправка как voice message)."""
        if not self._voice_recording:
            self._voice_recording = True
            self._voice_started_at = time.time()
            self._compose.action_btn.icon = "stop"
            if self._hint_label is not None:
                self._hint_label.text = "Идёт запись голосового сообщения... нажмите stop для отправки"
            self._voice_tick = Clock.schedule_interval(lambda *_: self._update_voice_hint(), 1.0)
            return
        self._voice_recording = False
        if self._voice_tick is not None:
            self._voice_tick.cancel()
            self._voice_tick = None
        self._compose.refresh_action_icon()
        duration = max(1, int(time.time() - self._voice_started_at))
        voice_text = f"🎤 Голосовое сообщение ({duration} сек)"
        self._compose.input.text = voice_text
        if self._hint_label is not None:
            self._hint_label.text = ""
        self._send()

    def _on_message_long_press(self, message: dict) -> None:
        is_mine = message.get("sender_id") == self._me["id"]

        def on_copy() -> None:
            Clipboard.copy(message.get("text", ""))

        def on_reply() -> None:
            self._reply_to = message
            assert self._reply_label is not None
            self._reply_label.text = f"Ответ: {_short_text(message.get('text', ''))}"
            self._reply_bar.opacity = 1

        def on_delete() -> None:
            if not is_mine:
                return
            msg_id = int(message.get("id") or 0)
            if msg_id <= 0:
                return
            threading.Thread(target=self._delete_message_worker, args=(msg_id,), daemon=True).start()

        MessageActionsSheet(on_copy=on_copy, on_reply=on_reply, on_delete=on_delete).show()

    def _delete_message_worker(self, message_id: int) -> None:
        try:
            self._api.delete_message(message_id)
        except ApiError as exc:
            _logger.warning("delete failed: %s", exc)
            return
        self._messages = [m for m in self._messages if int(m.get("id") or 0) != message_id]
        self._cache.replace_conversation(self._me["id"], self._peer["id"], self._messages)
        self._render_main(self._messages)

    def _clear_reply(self) -> None:
        self._reply_to = None
        if self._reply_label is not None:
            self._reply_label.text = ""
        self._reply_bar.opacity = 0

    def _update_voice_hint(self) -> None:
        if not self._voice_recording or self._hint_label is None:
            return
        duration = max(1, int(time.time() - self._voice_started_at))
        self._hint_label.text = f"Запись... {duration} сек"

    @mainthread
    def _append_main(self, message: dict) -> None:
        self._messages.append(message)
        self._append_widget(message, len(self._messages) - 1)
        self._scroll_to_bottom()
        if self._on_preview_changed is not None:
            self._on_preview_changed(self._peer["id"], message)

    def _scroll_to_bottom(self) -> None:
        Clock.schedule_once(lambda *_: setattr(self._scroll, "scroll_y", 0), 0.02)

    def handle_ws_event(self, event: dict) -> None:
        """Обработать событие из WebSocket (из внешнего цикла)."""
        if event.get("type") != "message":
            return
        data = event.get("data") or {}
        sender = int(data.get("sender_id", 0) or 0)
        recipient = int(data.get("recipient_id", 0) or 0)
        if sender == self._me["id"]:
            return
        if sender == self._peer["id"] or recipient == self._peer["id"]:
            self._append_main(data)
            self._cache.append(self._me["id"], self._peer["id"], data)


def _short_text(text: str, limit: int = 60) -> str:
    text = text.strip()
    return text if len(text) <= limit else f"{text[:limit - 1]}…"


def _within_group_window(prev_iso: str | None, next_iso: str | None) -> bool:
    try:
        prev = datetime.fromisoformat(str(prev_iso).replace("Z", "+00:00"))
        nxt = datetime.fromisoformat(str(next_iso).replace("Z", "+00:00"))
        return (nxt - prev).total_seconds() <= 7 * 60
    except Exception:
        return False
