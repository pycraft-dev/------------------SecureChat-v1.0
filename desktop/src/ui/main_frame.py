"""Главный фрейм чата: список контактов слева, переписка справа."""
from __future__ import annotations

import io
import logging
import tempfile
import threading
import time
import ctypes
import re
import wave
from datetime import datetime
from mimetypes import guess_extension
from pathlib import Path
from tkinter import filedialog
import tkinter as tk
from typing import Any, Callable
import winsound

import customtkinter as ctk
from PIL import Image, ImageTk

from src.core.api_client import ApiClient, ApiError
from src.core.cache import MessageCache
from src.core.ws_client import WebSocketClient
from src.ui.clipboard_bindings import enable_clipboard_bindings
from src.ui.theme import (
    ACCENT,
    ACCENT_HOVER,
    BG,
    BG_CARD,
    BG_ELEVATED,
    CORNER_RADIUS,
    DANGER,
    FONT_FAMILY,
    FONT_SIZE_BODY,
    FONT_SIZE_HEADING,
    FONT_SIZE_SMALL,
    SUCCESS,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from src.utils.i18n import t
from src.utils.settings_store import get_settings, save_settings

_logger = logging.getLogger(__name__)


class MainFrame(ctk.CTkFrame):
    """Основной экран чата."""

    def __init__(
        self,
        master: Any,
        api: ApiClient,
        current_user: dict,
        on_logout: Callable[[], None],
        on_settings: Callable[[], None],
        on_admin: Callable[[], None],
        on_production: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._me = current_user
        self._on_logout_cb = on_logout
        self._on_settings_cb = on_settings
        self._on_admin_cb = on_admin
        self._on_production_cb = on_production

        self._users: list[dict] = []
        self._selected_user: dict | None = None
        self._user_buttons: dict[int, ctk.CTkButton] = {}
        self._message_widgets: list[ctk.CTkFrame] = []
        self._messages_bottom_spacer: ctk.CTkFrame | None = None
        self._file_meta_cache: dict[int, dict] = {}
        self._image_preview_cache: dict[int, ctk.CTkImage] = {}
        self._image_preview_refs: list[ctk.CTkImage] = []
        self._image_temp_files: dict[int, Path] = {}
        self._lightbox_overlay: ctk.CTkFrame | None = None
        self._lightbox_image_label: tk.Label | None = None
        self._lightbox_close_btn: ctk.CTkButton | None = None
        self._lightbox_photo_ref: ImageTk.PhotoImage | None = None
        self._audio_temp_files: dict[int, Path] = {}
        self._audio_buttons: dict[int, ctk.CTkButton] = {}
        self._audio_progress: dict[int, ctk.CTkProgressBar] = {}
        self._audio_duration_labels: dict[int, ctk.CTkLabel] = {}
        self._audio_duration_seconds: dict[int, int] = {}
        self._audio_play_tokens: dict[int, int] = {}
        self._currently_playing_audio_id: int | None = None
        self._voice_recording_active = False
        self._voice_started_at = 0.0
        self._voice_temp_path: Path | None = None
        self._voice_max_seconds = 60
        self._voice_auto_stop_job: str | None = None
        self._last_ui_sender_id: int | None = None
        self._last_ui_message_time: datetime | None = None
        self._cache = MessageCache()
        self._ws: WebSocketClient | None = None
        self._presence: dict[int, str] = {}

        self._build_ui()
        self.after(100, self._start_ws)
        self.after(200, self._load_users)

    def _is_widget_alive(self, widget: tk.Misc | None) -> bool:
        """Проверить, что виджет существует и не уничтожен."""
        if widget is None:
            return False
        try:
            return bool(widget.winfo_exists())
        except Exception:
            return False

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0, minsize=260)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_chat_area()

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(self, fg_color=BG_ELEVATED, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(2, weight=1)
        sidebar.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(sidebar, fg_color=BG_ELEVATED)
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 4))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text=self._me.get("display_name") or self._me.get("login", ""),
            font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            header, text="\u2699", width=32, height=28, corner_radius=CORNER_RADIUS,
            fg_color=BG_CARD, hover_color=BG, command=self._on_settings_cb,
        ).grid(row=0, column=1, padx=(6, 0))
        next_column = 2
        if self._on_production_cb is not None:
            ctk.CTkButton(
                header, text="🏭", width=32, height=28, corner_radius=CORNER_RADIUS,
                fg_color=BG_CARD, hover_color=BG, command=self._on_production_cb,
            ).grid(row=0, column=next_column, padx=(6, 0))
            next_column += 1
        if str(self._me.get("role", "")) == "admin":
            ctk.CTkButton(
                header, text="\U0001f6e1", width=32, height=28, corner_radius=CORNER_RADIUS,
                fg_color=BG_CARD, hover_color=BG, command=self._on_admin_cb,
            ).grid(row=0, column=next_column, padx=(6, 0))
            next_column += 1
        ctk.CTkButton(
            header, text="\u23FB", width=32, height=28, corner_radius=CORNER_RADIUS,
            fg_color=BG_CARD, hover_color=DANGER, command=self._logout,
        ).grid(row=0, column=next_column, padx=(6, 0))

        self._search_entry = ctk.CTkEntry(
            sidebar, placeholder_text=t("main.search"), corner_radius=CORNER_RADIUS,
            font=(FONT_FAMILY, FONT_SIZE_SMALL), height=32,
        )
        self._search_entry.grid(row=1, column=0, sticky="ew", padx=12, pady=6)
        enable_clipboard_bindings(self._search_entry)
        self._search_entry.bind("<KeyRelease>", lambda _e: self._render_users())

        self._users_scroll = ctk.CTkScrollableFrame(sidebar, fg_color=BG_ELEVATED)
        self._users_scroll.grid(row=2, column=0, sticky="nsew", padx=6, pady=6)

        footer = ctk.CTkLabel(
            sidebar, text=t("common.copyright"),
            font=(FONT_FAMILY, FONT_SIZE_SMALL - 1), text_color=TEXT_SECONDARY,
        )
        footer.grid(row=3, column=0, pady=(4, 8))

    def _build_chat_area(self) -> None:
        area = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        area.grid(row=0, column=1, sticky="nsew")
        area.grid_rowconfigure(1, weight=1)
        area.grid_columnconfigure(0, weight=1)
        self._chat_area = area

        self._chat_header = ctk.CTkLabel(
            area, text=t("main.no_chat"),
            font=(FONT_FAMILY, FONT_SIZE_HEADING, "bold"),
            text_color=TEXT_PRIMARY, anchor="w",
        )
        self._chat_header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))

        self._messages_scroll = ctk.CTkScrollableFrame(area, fg_color=BG)
        self._messages_scroll.grid(row=1, column=0, sticky="nsew", padx=16, pady=(4, 2))

        compose = ctk.CTkFrame(area, fg_color="#1f2937", corner_radius=18)
        compose.grid(row=4, column=0, sticky="ew", padx=16, pady=(4, 0))
        compose.grid_columnconfigure(1, weight=0)
        compose.grid_columnconfigure(2, weight=1)

        self._btn_emoji = ctk.CTkButton(
            compose,
            text="☺",
            width=42,
            height=42,
            corner_radius=21,
            fg_color="#2f3b52",
            hover_color="#3a4a66",
            text_color="#f3f4f6",
            font=(FONT_FAMILY, FONT_SIZE_BODY + 2),
            command=lambda: self._set_status("Emoji пока в разработке"),
        )
        self._btn_emoji.grid(row=0, column=0, padx=(8, 4), pady=8)

        self._btn_attach = ctk.CTkButton(
            compose,
            text="📎",
            width=42,
            height=42,
            corner_radius=21,
            fg_color="#2f3b52",
            hover_color="#3a4a66",
            text_color="#f3f4f6",
            font=(FONT_FAMILY, FONT_SIZE_BODY + 2),
            command=self._attach_file,
        )
        self._btn_attach.grid(row=0, column=1, padx=(4, 6), pady=8)

        self._entry_message = ctk.CTkTextbox(
            compose,
            height=44,
            corner_radius=16,
            font=(FONT_FAMILY, FONT_SIZE_BODY),
            fg_color="#111827",
            text_color="#f3f4f6",
            border_width=0,
        )
        self._entry_message.grid(row=0, column=2, sticky="ew", padx=6, pady=8)
        enable_clipboard_bindings(self._entry_message)
        self._entry_message.insert("1.0", "")
        self._entry_message.bind("<KeyRelease>", lambda _e: self._refresh_action_button())
        self._entry_message.bind("<Return>", self._on_enter)

        self._btn_action = ctk.CTkButton(
            compose,
            text="🎤",
            width=42,
            height=42,
            corner_radius=21,
            fg_color="#2f3b52",
            hover_color="#3a4a66",
            text_color="#f3f4f6",
            font=(FONT_FAMILY, FONT_SIZE_BODY + 2),
            command=self._toggle_voice_recording,
        )
        self._btn_action.grid(row=0, column=3, columnspan=2, padx=(6, 8), pady=8)
        self._refresh_action_button()

        self._progress = ctk.CTkProgressBar(area)
        self._progress.set(0)
        self._progress.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 4))
        self._progress.grid_remove()

        self._status_bar = ctk.CTkLabel(
            area, text="", font=(FONT_FAMILY, FONT_SIZE_SMALL), text_color=TEXT_SECONDARY,
        )
        self._status_bar.grid(row=3, column=0, sticky="w", padx=20, pady=(0, 4))
        self._build_lightbox()

    def _on_enter(self, event) -> str | None:
        if event.state & 0x0001:
            return None
        self._send_message()
        return "break"

    def _logout(self) -> None:
        settings = get_settings()
        try:
            if settings.refresh_token:
                self._api.logout(settings.refresh_token)
        except Exception:
            pass
        settings.refresh_token = ""
        save_settings()
        if self._ws is not None:
            self._ws.stop()
        self._on_logout_cb()

    def _load_users(self) -> None:
        def worker() -> None:
            try:
                users = self._api.list_users()
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                return
            self._users = [u for u in users if u["id"] != self._me["id"]]
            self.after(0, self._render_users)

        threading.Thread(target=worker, daemon=True).start()

    def _render_users(self) -> None:
        if not self._is_widget_alive(self._users_scroll):
            return
        for child in self._users_scroll.winfo_children():
            try:
                child.destroy()
            except Exception:
                continue
        self._user_buttons.clear()
        query = ""
        if self._is_widget_alive(self._search_entry):
            query = self._search_entry.get().strip().lower()
        for user in self._users:
            name = (user.get("display_name") or user.get("login", "")).strip()
            if query and query not in name.lower() and query not in user.get("login", "").lower():
                continue
            status_symbol = "\u25CF" if self._presence.get(user["id"]) == "online" or user.get("status") == "online" else "\u25CB"
            btn = ctk.CTkButton(
                self._users_scroll,
                text=f"{status_symbol}  {name}",
                anchor="w",
                corner_radius=CORNER_RADIUS,
                fg_color=BG_CARD if self._selected_user and self._selected_user["id"] == user["id"] else "transparent",
                hover_color=BG_CARD,
                text_color=TEXT_PRIMARY,
                height=36,
                command=lambda u=user: self._select_user(u),
            )
            btn.pack(fill="x", padx=4, pady=2)
            self._user_buttons[user["id"]] = btn

    def _select_user(self, user: dict) -> None:
        self._selected_user = user
        title_status = t("main.online") if self._presence.get(user["id"]) == "online" or user.get("status") == "online" else t("main.offline")
        self._chat_header.configure(
            text=f"{user.get('display_name') or user.get('login')}  ·  {title_status}"
        )
        self._render_users()
        self._load_history(user["id"])

    def _load_history(self, peer_id: int) -> None:
        for w in self._message_widgets:
            try:
                w.destroy()
            except Exception:
                continue
        self._message_widgets.clear()
        self._set_status(t("main.history_loading"))

        def worker() -> None:
            try:
                messages = self._api.get_messages(peer_id)
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                return
            self._cache.replace_conversation(self._me["id"], peer_id, messages)
            self.after(0, lambda: self._render_messages(messages))
            self.after(0, lambda: self._set_status(""))

        threading.Thread(target=worker, daemon=True).start()

    def _render_messages(self, messages: list[dict]) -> None:
        if not self._is_widget_alive(self._messages_scroll):
            return
        self._last_ui_sender_id = None
        self._last_ui_message_time = None
        for message in messages:
            self._append_message_widget(message)
        self._ensure_messages_bottom_spacer()
        self.after(50, self._scroll_to_bottom)

    def _append_message_widget(self, message: dict) -> None:
        if not self._is_widget_alive(self._messages_scroll):
            return
        sender_id = int(message.get("sender_id", 0) or 0)
        my_id = int(self._me.get("id", 0) or 0)
        is_mine = sender_id == my_id
        msg_time = _parse_iso_datetime(message.get("created_at"))
        grouped = (
            self._last_ui_sender_id == sender_id
            and self._last_ui_message_time is not None
            and msg_time is not None
            and (msg_time - self._last_ui_message_time).total_seconds() < 7 * 60
        )
        row = ctk.CTkFrame(self._messages_scroll, fg_color=BG)
        row.pack(fill="x", pady=(2 if grouped else 6, 2))

        if is_mine:
            content = ctk.CTkFrame(row, fg_color=BG)
            content.pack(anchor="e", padx=8)
            bubble = ctk.CTkFrame(
                content,
                fg_color=ACCENT,
                corner_radius=CORNER_RADIUS,
            )
            bubble.pack(anchor="e", ipadx=10, ipady=8)
        else:
            content = ctk.CTkFrame(row, fg_color=BG)
            content.pack(anchor="w", padx=8)
            if grouped:
                ctk.CTkFrame(content, fg_color=BG, width=32, height=28).pack(side="left")
            else:
                ctk.CTkLabel(
                    content,
                    text=_initials(message.get("sender_name") or self._selected_user_name()),
                    width=28,
                    height=28,
                    fg_color="#334155",
                    corner_radius=14,
                    text_color="#e2e8f0",
                    font=(FONT_FAMILY, FONT_SIZE_SMALL, "bold"),
                ).pack(side="left", padx=(0, 6))
            bubble = ctk.CTkFrame(
                content,
                fg_color="#2b3446",
                corner_radius=CORNER_RADIUS,
            )
            bubble.pack(side="left", ipadx=10, ipady=8)
        message_text = str(message.get("text", ""))
        message_label = ctk.CTkLabel(
            bubble,
            text=message_text,
            wraplength=520,
            justify="left",
            font=(FONT_FAMILY, FONT_SIZE_BODY),
            text_color="#ffffff" if is_mine else TEXT_PRIMARY,
        )
        message_label.pack(anchor="w", padx=4, pady=(2, 0))
        ts = _fmt_ts(message.get("created_at"))
        meta_parts = [ts]
        if message.get("attached_file_id"):
            meta_parts.append(f"\U0001F4CE #{message['attached_file_id']}")
        ctk.CTkLabel(
            bubble,
            text="   ".join(meta_parts),
            font=(FONT_FAMILY, FONT_SIZE_SMALL - 1),
            text_color="#dbeafe" if is_mine else TEXT_SECONDARY,
        ).pack(anchor="e", padx=4, pady=(2, 0))

        if message.get("attached_file_id"):
            attached_file_id = int(message["attached_file_id"])
            self._attach_image_preview(
                bubble=bubble,
                file_id=attached_file_id,
                is_mine=is_mine,
                message_label=message_label,
                message_text=message_text,
            )
            actions = ctk.CTkFrame(bubble, fg_color="transparent")
            actions.pack(anchor="e", padx=4, pady=(4, 2))

            play_btn = ctk.CTkButton(
                actions,
                text="▶",
                width=30,
                height=24,
                corner_radius=CORNER_RADIUS,
                fg_color=BG_ELEVATED,
                hover_color=BG,
                state="disabled",
            )
            play_btn.pack(side="left", padx=(0, 4))
            self._audio_buttons[attached_file_id] = play_btn

            progress = ctk.CTkProgressBar(actions, width=120, height=6, progress_color=ACCENT)
            progress.set(0.0)
            progress.pack(side="left", padx=(0, 6))
            self._audio_progress[attached_file_id] = progress

            duration_label = ctk.CTkLabel(
                actions,
                text="0:00",
                font=(FONT_FAMILY, FONT_SIZE_SMALL - 1),
                text_color="#dbeafe" if is_mine else TEXT_SECONDARY,
            )
            duration_label.pack(side="left", padx=(0, 6))
            self._audio_duration_labels[attached_file_id] = duration_label
            self._audio_duration_seconds[attached_file_id] = _parse_voice_duration_seconds(message_text)
            self._prepare_audio_button(attached_file_id)

            ctk.CTkButton(
                actions,
                text=t("main.download_file"),
                height=24,
                corner_radius=CORNER_RADIUS,
                fg_color=BG_ELEVATED,
                hover_color=BG,
                command=lambda fid=attached_file_id: self._download_file(fid),
            ).pack(side="left")

        self._message_widgets.append(row)
        self._ensure_messages_bottom_spacer()
        self._last_ui_sender_id = sender_id
        self._last_ui_message_time = msg_time

    def _ensure_messages_bottom_spacer(self) -> None:
        """Держать нижний отступ, чтобы последние сообщения не прятались под панелью ввода."""
        if not self._is_widget_alive(self._messages_scroll):
            return
        if self._messages_bottom_spacer is None:
            self._messages_bottom_spacer = ctk.CTkFrame(self._messages_scroll, fg_color=BG, height=72)
        if not self._is_widget_alive(self._messages_bottom_spacer):
            return
        try:
            self._messages_bottom_spacer.pack_forget()
            self._messages_bottom_spacer.pack(fill="x", pady=(2, 0))
        except Exception:
            return

    def _attach_image_preview(
        self,
        bubble: ctk.CTkFrame,
        file_id: int,
        is_mine: bool,
        message_label: ctk.CTkLabel,
        message_text: str,
    ) -> None:
        """Показать миниатюру, если вложение является изображением."""
        placeholder = ctk.CTkLabel(
            bubble,
            text="Загрузка изображения...",
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
            text_color="#dbeafe" if is_mine else TEXT_SECONDARY,
        )
        placeholder.pack(anchor="w", padx=4, pady=(4, 0))

        def worker() -> None:
            try:
                meta = self._file_meta_cache.get(file_id)
                if meta is None:
                    meta = self._api.file_info(file_id)
                    self._file_meta_cache[file_id] = meta
                mime = str(meta.get("mime") or "").lower()
                if not mime.startswith("image/"):
                    self.after(0, placeholder.destroy)
                    return

                preview = self._image_preview_cache.get(file_id)
                if preview is None:
                    raw = self._api.download_file_bytes(file_id)
                    image = Image.open(io.BytesIO(raw))
                    image.load()
                    image.thumbnail((420, 320))
                    preview = ctk.CTkImage(light_image=image, dark_image=image, size=image.size)
                    self._image_preview_cache[file_id] = preview

                def show_preview() -> None:
                    placeholder.destroy()
                    original_name = str(meta.get("original_name") or "").strip().lower()
                    message_name = message_text.strip().lower()
                    # Если текст сообщения равен имени файла, прячем его как "технический" заголовок.
                    if original_name and message_name == original_name:
                        message_label.pack_forget()
                    self._image_preview_refs.append(preview)
                    preview_label = ctk.CTkLabel(bubble, text="", image=preview)
                    preview_label.pack(anchor="w", padx=4, pady=(4, 2))
                    preview_label.configure(cursor="hand2")
                    preview_label.bind("<Button-1>", lambda _e: self._open_image_preview(file_id))

                self.after(0, show_preview)
            except Exception as exc:
                _logger.debug("Не удалось показать превью изображения #%s: %s", file_id, exc)
                self.after(0, placeholder.destroy)

        threading.Thread(target=worker, daemon=True).start()

    def _open_image_preview(self, file_id: int) -> None:
        """Открыть изображение в встроенном лайтбоксе."""
        self._set_status("Открытие изображения...")

        def worker() -> None:
            try:
                meta = self._file_meta_cache.get(file_id)
                if meta is None:
                    meta = self._api.file_info(file_id)
                    self._file_meta_cache[file_id] = meta
                mime = str(meta.get("mime") or "").lower()
                if not mime.startswith("image/"):
                    self.after(0, lambda: self._set_status("Файл не является изображением", False))
                    return

                raw = self._api.download_file_bytes(file_id)
                image = Image.open(io.BytesIO(raw))
                image.load()

                def show_lightbox() -> None:
                    self._show_lightbox(image)

                self.after(0, show_lightbox)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, False))
                return
            except Exception as exc:
                self.after(0, lambda m=f"Не удалось открыть изображение: {exc}": self._set_status(m, False))
                return
            self.after(0, lambda: self._set_status(""))

        threading.Thread(target=worker, daemon=True).start()

    def _build_lightbox(self) -> None:
        """Создать скрытый оверлей-лайтбокс внутри области чата."""
        overlay = ctk.CTkFrame(self._chat_area, fg_color="#0b1020", corner_radius=0)
        overlay.place_forget()
        overlay.grid_rowconfigure(0, weight=0)
        overlay.grid_rowconfigure(1, weight=1)
        overlay.grid_columnconfigure(0, weight=1)
        overlay.bind("<Button-1>", lambda _e: self._hide_lightbox())

        top = ctk.CTkFrame(overlay, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 6))
        top.grid_columnconfigure(0, weight=1)

        close_btn = ctk.CTkButton(
            top,
            text="✕",
            width=36,
            height=32,
            fg_color="#1f2937",
            hover_color="#374151",
            corner_radius=8,
            command=self._hide_lightbox,
        )
        close_btn.grid(row=0, column=1, sticky="e")

        image_label = tk.Label(overlay, text="", bg="#0b1020")
        image_label.grid(row=1, column=0, sticky="nsew", padx=24, pady=(8, 20))
        image_label.bind("<Button-1>", lambda _e: "break")

        self._lightbox_overlay = overlay
        self._lightbox_close_btn = close_btn
        self._lightbox_image_label = image_label
        self.bind("<Escape>", lambda _e: self._hide_lightbox())

    def _show_lightbox(self, image: Image.Image) -> None:
        if self._lightbox_overlay is None or self._lightbox_image_label is None:
            return
        area_w = max(640, self._chat_area.winfo_width())
        area_h = max(480, self._chat_area.winfo_height())
        max_w = int(area_w * 0.88)
        max_h = int(area_h * 0.82)
        preview = image.copy()
        preview.thumbnail((max_w, max_h))
        self._lightbox_photo_ref = ImageTk.PhotoImage(preview)
        self._lightbox_image_label.configure(image=self._lightbox_photo_ref, text="")
        self._lightbox_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._lightbox_overlay.lift()

    def _hide_lightbox(self) -> None:
        if self._lightbox_overlay is None:
            return
        self._lightbox_overlay.place_forget()
        if self._lightbox_image_label is not None:
            self._lightbox_image_label.configure(image=None, text="")
        self._lightbox_photo_ref = None

    def _prepare_audio_button(self, file_id: int) -> None:
        """Включить кнопку прослушивания, если вложение является аудио."""
        btn = self._audio_buttons.get(file_id)
        if btn is None:
            return

        def worker() -> None:
            try:
                meta = self._file_meta_cache.get(file_id)
                if meta is None:
                    meta = self._api.file_info(file_id)
                    self._file_meta_cache[file_id] = meta
                mime = str(meta.get("mime") or "").lower()
                is_audio = mime.startswith("audio/") or str(meta.get("original_name", "")).lower().endswith(".wav")
            except Exception as exc:
                _logger.debug("Не удалось определить тип файла #%s: %s", file_id, exc)
                is_audio = False

            def apply_state() -> None:
                current_btn = self._audio_buttons.get(file_id)
                if current_btn is None:
                    return
                if is_audio:
                    current_btn.configure(
                        state="normal",
                        command=lambda fid=file_id: self._toggle_audio_playback(fid),
                    )
                    self._ensure_audio_duration(file_id)
                else:
                    current_btn.destroy()
                    self._audio_buttons.pop(file_id, None)
                    progress = self._audio_progress.pop(file_id, None)
                    if progress is not None:
                        progress.destroy()
                    duration = self._audio_duration_labels.pop(file_id, None)
                    if duration is not None:
                        duration.destroy()

            self.after(0, apply_state)

        threading.Thread(target=worker, daemon=True).start()

    def _toggle_audio_playback(self, file_id: int) -> None:
        """Запустить/остановить воспроизведение аудио-вложения."""
        if self._currently_playing_audio_id == file_id:
            winsound.PlaySound(None, 0)
            self._set_audio_button_state(file_id, is_playing=False)
            self._set_audio_progress(file_id, 0.0)
            self._currently_playing_audio_id = None
            self._audio_play_tokens[file_id] = self._audio_play_tokens.get(file_id, 0) + 1
            return

        if self._currently_playing_audio_id is not None:
            winsound.PlaySound(None, 0)
            self._set_audio_button_state(self._currently_playing_audio_id, is_playing=False)
            self._set_audio_progress(self._currently_playing_audio_id, 0.0)
            self._audio_play_tokens[self._currently_playing_audio_id] = (
                self._audio_play_tokens.get(self._currently_playing_audio_id, 0) + 1
            )
            self._currently_playing_audio_id = None

        def worker() -> None:
            try:
                path = self._audio_temp_files.get(file_id)
                if path is None or not path.exists():
                    meta = self._file_meta_cache.get(file_id)
                    if meta is None:
                        meta = self._api.file_info(file_id)
                        self._file_meta_cache[file_id] = meta
                    original_name = str(meta.get("original_name") or f"voice_{file_id}.wav")
                    suffix = Path(original_name).suffix or ".wav"
                    bytes_data = self._api.download_file_bytes(file_id)
                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                        tmp.write(bytes_data)
                        path = Path(tmp.name)
                    self._audio_temp_files[file_id] = path
                self._ensure_audio_duration(file_id, path=path)

                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            except Exception as exc:
                self.after(0, lambda: self._set_status(f"Не удалось воспроизвести аудио: {exc}", DANGER))
                return

            def mark_playing() -> None:
                self._currently_playing_audio_id = file_id
                self._set_audio_button_state(file_id, is_playing=True)
                self._set_audio_progress(file_id, 0.0)

            self.after(0, mark_playing)
            duration = max(1, int(self._audio_duration_seconds.get(file_id, 1)))
            token = self._audio_play_tokens.get(file_id, 0) + 1
            self._audio_play_tokens[file_id] = token
            for sec in range(duration):
                time.sleep(1)
                if self._audio_play_tokens.get(file_id) != token:
                    return
                self.after(0, lambda p=(sec + 1) / duration, fid=file_id: self._set_audio_progress(fid, p))
            if self._audio_play_tokens.get(file_id) == token:
                self.after(0, lambda: self._set_audio_button_state(file_id, is_playing=False))
                self.after(0, lambda: self._set_audio_progress(file_id, 0.0))
                self._currently_playing_audio_id = None

        threading.Thread(target=worker, daemon=True).start()

    def _set_audio_button_state(self, file_id: int, is_playing: bool) -> None:
        btn = self._audio_buttons.get(file_id)
        if btn is None:
            return
        btn.configure(text="■" if is_playing else "▶")

    def _set_audio_progress(self, file_id: int, value: float) -> None:
        progress = self._audio_progress.get(file_id)
        if progress is None:
            return
        progress.set(min(1.0, max(0.0, value)))

    def _ensure_audio_duration(self, file_id: int, path: Path | None = None) -> None:
        if self._audio_duration_seconds.get(file_id, 0) > 0:
            self._set_audio_duration_label(file_id, self._audio_duration_seconds[file_id])
            return
        if path is None:
            path = self._audio_temp_files.get(file_id)
        if path is None or not path.exists():
            return
        try:
            with wave.open(str(path), "rb") as wav:
                frames = wav.getnframes()
                rate = wav.getframerate()
                seconds = int(frames / rate) if rate else 0
        except Exception:
            seconds = 0
        if seconds > 0:
            self._audio_duration_seconds[file_id] = seconds
            self.after(0, lambda: self._set_audio_duration_label(file_id, seconds))

    def _set_audio_duration_label(self, file_id: int, seconds: int) -> None:
        label = self._audio_duration_labels.get(file_id)
        if label is None:
            return
        mm = seconds // 60
        ss = seconds % 60
        label.configure(text=f"{mm}:{ss:02d}")

    def _scroll_to_bottom(self) -> None:
        try:
            canvas = self._messages_scroll._parent_canvas  # type: ignore[attr-defined]
            canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _send_message(self) -> None:
        if self._selected_user is None:
            return
        text = self._message_text()
        if not text:
            return
        self._entry_message.delete("1.0", "end")
        self._refresh_action_button()
        peer_id = self._selected_user["id"]

        def worker() -> None:
            try:
                msg = self._api.post_message(peer_id=peer_id, text=text)
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                return
            self._cache.append_message(self._me["id"], peer_id, msg)
            self.after(0, lambda: self._append_message_widget(msg))
            self.after(0, self._scroll_to_bottom)

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_action_button(self) -> None:
        """Переключить кнопку действия: микрофон (пусто) или отправка (есть текст)."""
        if self._voice_recording_active:
            self._btn_action.configure(text="■", fg_color=DANGER, hover_color="#b91c1c", command=self._toggle_voice_recording)
            return
        has_text = bool(self._message_text())
        if has_text:
            self._btn_action.configure(text="➤", fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self._send_message)
        else:
            self._btn_action.configure(text="🎤", fg_color="#2f3b52", hover_color="#3a4a66", command=self._toggle_voice_recording)

    def _message_text(self) -> str:
        return self._entry_message.get("1.0", "end").strip()

    def _selected_user_name(self) -> str:
        if self._selected_user is None:
            return "U"
        return str(self._selected_user.get("display_name") or self._selected_user.get("login") or "U")

    def _attach_file(self) -> None:
        if self._selected_user is None:
            self._set_status(t("main.no_chat"), DANGER)
            return
        path_str = filedialog.askopenfilename(title=t("main.attach"))
        if not path_str:
            return
        path = Path(path_str)
        if not path.exists() or not path.is_file():
            self._set_status(t("common.error"), DANGER)
            return
        peer_id = self._selected_user["id"]
        self._progress.grid()
        self._progress.set(0.1)
        self._set_status(f"{t('main.sending_file')} {path.name}")

        def worker() -> None:
            try:
                file_rec = self._api.upload_file(path, recipient_id=peer_id)
                msg = self._api.post_message(
                    peer_id=peer_id, text=path.name, attached_file_id=file_rec["id"]
                )
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                self.after(0, self._progress.grid_remove)
                return
            self._cache.append_message(self._me["id"], peer_id, msg)
            self.after(0, lambda: self._append_message_widget(msg))
            self.after(0, self._scroll_to_bottom)
            self.after(0, lambda: self._progress.set(1.0))
            self.after(600, self._progress.grid_remove)
            self.after(0, lambda: self._set_status(""))

        threading.Thread(target=worker, daemon=True).start()

    def _download_file(self, file_id: int) -> None:
        def suggest_and_prompt(file_meta: dict) -> None:
            original_name = str(file_meta.get("original_name") or "").strip()
            mime = str(file_meta.get("mime") or "").strip()
            suggested = original_name or f"file_{file_id}"
            if "." not in Path(suggested).name and mime:
                ext = guess_extension(mime, strict=False) or ""
                if ext:
                    suggested = f"{suggested}{ext}"
            filetypes = [("All files", "*.*")]
            if mime.startswith("text/"):
                filetypes.insert(0, ("Text files", "*.txt *.md *.log *.json *.csv"))
            elif mime.startswith("image/"):
                filetypes.insert(0, ("Images", "*.png *.jpg *.jpeg *.gif *.webp *.bmp"))
            save_to = filedialog.asksaveasfilename(
                title=t("main.download_file"),
                initialfile=suggested,
                defaultextension=Path(suggested).suffix if Path(suggested).suffix else "",
                filetypes=filetypes,
            )
            if not save_to:
                return

            def download_worker() -> None:
                try:
                    self._api.download_file(file_id, Path(save_to))
                except ApiError as exc:
                    self.after(0, lambda: self._set_status(str(exc), DANGER))
                    return
                self.after(0, lambda: self._set_status(t("settings.saved"), SUCCESS))

            threading.Thread(target=download_worker, daemon=True).start()

        def worker() -> None:
            try:
                file_meta = self._api.file_info(file_id)
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                return
            self.after(0, lambda: suggest_and_prompt(file_meta))

        threading.Thread(target=worker, daemon=True).start()

    def _toggle_voice_recording(self) -> None:
        """Запуск/остановка записи голосового сообщения."""
        if self._selected_user is None:
            self._set_status(t("main.no_chat"), DANGER)
            return
        if not self._voice_recording_active:
            self._start_voice_recording()
        else:
            self._stop_voice_recording_and_send()

    def _start_voice_recording(self) -> None:
        try:
            self._voice_temp_path = Path(tempfile.gettempdir()) / f"securechat_voice_{int(time.time() * 1000)}.wav"
            _mci("close securechat_rec", ignore_error=True)
            _mci("open new type waveaudio alias securechat_rec")
            _mci("set securechat_rec time format ms")
            _mci("record securechat_rec")
        except Exception as exc:
            self._set_status(f"Не удалось начать запись: {exc}", DANGER)
            return
        self._voice_recording_active = True
        self._voice_started_at = time.time()
        self._refresh_action_button()
        self._set_status("Идет запись... Нажмите ■ для отправки.", SUCCESS)
        self._voice_auto_stop_job = self.after(self._voice_max_seconds * 1000, self._stop_voice_recording_and_send)

    def _stop_voice_recording_and_send(self) -> None:
        if not self._voice_recording_active:
            return
        if self._voice_auto_stop_job is not None:
            self.after_cancel(self._voice_auto_stop_job)
            self._voice_auto_stop_job = None
        self._voice_recording_active = False
        self._refresh_action_button()
        try:
            _mci("stop securechat_rec")
            if self._voice_temp_path is None:
                raise RuntimeError("Не удалось подготовить путь файла для записи.")
            _mci(f'save securechat_rec "{self._voice_temp_path}"')
        except Exception:
            self._set_status("Ошибка остановки записи. Проверьте микрофон.", DANGER)
            try:
                _mci("close securechat_rec", ignore_error=True)
            except Exception:
                pass
            self._voice_temp_path = None
            return
        finally:
            _mci("close securechat_rec", ignore_error=True)

        duration = max(0.0, time.time() - self._voice_started_at)
        if self._voice_temp_path is None or not self._voice_temp_path.exists() or duration < 0.5:
            self._set_status("Запись слишком короткая, попробуйте еще раз.", DANGER)
            return
        peer_id = int(self._selected_user["id"]) if self._selected_user else 0
        self._set_status("Отправка голосового сообщения...")

        def worker() -> None:
            tmp_path = self._voice_temp_path
            self._voice_temp_path = None
            try:
                if tmp_path is None:
                    raise RuntimeError("Файл голосового сообщения не найден.")
                file_rec = self._api.upload_file(tmp_path, recipient_id=peer_id)
                msg = self._api.post_message(
                    peer_id=peer_id,
                    text=f"🎤 Голосовое сообщение ({int(duration)} сек)",
                    attached_file_id=file_rec["id"],
                )
            except ApiError as exc:
                self.after(0, lambda: self._set_status(str(exc), DANGER))
                return
            except Exception as exc:
                self.after(0, lambda: self._set_status(f"Ошибка записи: {exc}", DANGER))
                return
            finally:
                if tmp_path is not None and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

            self._cache.append_message(self._me["id"], peer_id, msg)
            self.after(0, lambda: self._append_message_widget(msg))
            self.after(0, self._scroll_to_bottom)
            self.after(0, lambda: self._set_status(""))

        threading.Thread(target=worker, daemon=True).start()

    def _start_ws(self) -> None:
        def on_event(event: dict) -> None:
            if not self._is_widget_alive(self):
                return
            try:
                self.after(0, lambda: self._handle_ws_event(event))
            except tk.TclError:
                return

        self._ws = WebSocketClient(self._api.base_url, self._api.access_token, on_event)
        self._ws.start()

    def _handle_ws_event(self, event: dict) -> None:
        etype = event.get("type")
        data = event.get("data") or {}
        if etype == "message":
            sender = int(data.get("sender_id", 0) or 0)
            recipient = int(data.get("recipient_id", 0) or 0)
            if sender == self._me["id"]:
                return
            if self._selected_user and sender == self._selected_user["id"]:
                self._append_message_widget(data)
                self._scroll_to_bottom()
            self._cache.append_message(self._me["id"], sender if recipient == self._me["id"] else recipient, data)
        elif etype == "presence":
            user_id = int(data.get("user_id", 0) or 0)
            self._presence[user_id] = data.get("status", "online")
            self._render_users()

    def _set_status(self, text: str, color: str = TEXT_SECONDARY) -> None:
        if not self._is_widget_alive(self._status_bar):
            return
        self._status_bar.configure(text=text, text_color=color)


def _fmt_ts(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%d.%m %H:%M")
    except Exception:
        return iso


def _parse_iso_datetime(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except Exception:
        return None


def _initials(name: str) -> str:
    parts = [p for p in str(name).strip().split() if p]
    if not parts:
        return "U"
    if len(parts) == 1:
        return parts[0][:1].upper()
    return (parts[0][:1] + parts[1][:1]).upper()


def _parse_voice_duration_seconds(text: str) -> int:
    match = re.search(r"\((\d+)\s*сек\)", text.lower())
    if not match:
        return 0
    try:
        return int(match.group(1))
    except ValueError:
        return 0


def _mci(command: str, ignore_error: bool = False) -> str:
    """Выполнить MCI-команду winmm (Windows) и вернуть ответ строки."""
    if not hasattr(ctypes, "windll") or not hasattr(ctypes.windll, "winmm"):
        raise RuntimeError("Голосовые сообщения поддерживаются только на Windows.")
    buffer = ctypes.create_unicode_buffer(255)
    error = ctypes.windll.winmm.mciSendStringW(command, buffer, 254, 0)
    if error and not ignore_error:
        err_buf = ctypes.create_unicode_buffer(255)
        ctypes.windll.winmm.mciGetErrorStringW(error, err_buf, 254)
        raise RuntimeError(err_buf.value or f"MCI error {error}")
    return buffer.value
