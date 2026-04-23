"""Экран списка пользователей / контактов."""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable

from kivy.clock import mainthread
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.list import MDList, ThreeLineAvatarIconListItem
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField
from kivymd.uix.toolbar import MDTopAppBar

from src.core.api_client import ApiClient, ApiError
from src.core.cache import MessageCache
from src.utils.i18n import t


class ChatListScreen(MDScreen):
    """Список контактов."""

    def __init__(
        self,
        api: ApiClient,
        current_user: dict,
        on_select: Callable[[dict], None],
        on_settings: Callable[[], None],
        on_logout: Callable[[], None],
        on_production: Callable[[], None] | None = None,
        get_unread: Callable[[int], int] | None = None,
        mark_read: Callable[[int], None] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name="chat_list", **kwargs)
        self._api = api
        self._me = current_user
        self._on_select = on_select
        self._on_settings = on_settings
        self._on_logout = on_logout
        self._on_production = on_production
        self._get_unread = get_unread
        self._mark_read = mark_read
        self._users: list[dict] = []
        self._preview_by_peer: dict[int, dict] = {}
        self._cache = MessageCache()
        self._build()
        self.refresh()

    def _build(self) -> None:
        root = MDBoxLayout(orientation="vertical")
        self.add_widget(root)

        right_actions: list[list[Any]] = []
        if self._on_production is not None:
            right_actions.append(["factory", lambda _x: self._on_production()])
        right_actions.append(["cog", lambda _x: self._on_settings()])
        right_actions.append(["logout", lambda _x: self._on_logout()])
        root.add_widget(
            MDTopAppBar(
                title=self._me.get("display_name") or self._me.get("login") or "SecureChat",
                right_action_items=right_actions,
            )
        )

        self._search = MDTextField(
            hint_text=t("main.search"),
            mode="rectangle",
            size_hint_y=None,
            height=dp(48),
            pos_hint={"center_x": 0.5},
        )
        self._search.bind(text=lambda *_: self._render())
        root.add_widget(self._search)

        scroll = MDScrollView()
        self._list = MDList()
        scroll.add_widget(self._list)
        root.add_widget(scroll)

    def refresh(self) -> None:
        """Перезагрузить список пользователей."""
        self._preview_by_peer.update(self._cache.latest_by_peer(int(self._me["id"])))

        def worker() -> None:
            try:
                users = self._api.list_users()
            except ApiError:
                return
            self._users = [u for u in users if u["id"] != self._me["id"]]
            for user in self._users:
                peer_id = int(user["id"])
                try:
                    messages = self._api.get_messages(peer_id, limit=1)
                except ApiError:
                    continue
                if messages:
                    self._preview_by_peer[peer_id] = messages[-1]
            self._render_main()

        threading.Thread(target=worker, daemon=True).start()

    @mainthread
    def _render_main(self) -> None:
        self._render()

    def _render(self) -> None:
        query = (self._search.text or "").strip().lower()
        self._list.clear_widgets()
        for user in self._users:
            name = (user.get("display_name") or user.get("login", "")).strip()
            if query and query not in name.lower() and query not in user.get("login", "").lower():
                continue
            status = "в сети" if user.get("status") == "online" else "не в сети"
            peer_id = int(user["id"])
            preview = self._preview_by_peer.get(peer_id)
            preview_text = _preview_text(preview)
            preview_time = _preview_time(preview)
            unread = self._get_unread(peer_id) if self._get_unread is not None else 0
            if unread > 0:
                title = f"{name}   ({unread})"
            else:
                title = name
            item = ThreeLineAvatarIconListItem(
                text=title,
                secondary_text=f"{status} · {preview_time}",
                tertiary_text=preview_text,
            )
            item.bind(on_release=lambda _w, u=user: self._open_chat(u))
            self._list.add_widget(item)

    def _open_chat(self, user: dict) -> None:
        peer_id = int(user["id"])
        if self._mark_read is not None:
            self._mark_read(peer_id)
        self._on_select(user)

    @mainthread
    def ingest_message_preview(self, peer_id: int, message: dict) -> None:
        """Обновить превью последнего сообщения для одного контакта."""
        self._preview_by_peer[int(peer_id)] = message
        self._render()


def _preview_text(message: dict | None) -> str:
    if not message:
        return "Нет сообщений"
    text = str(message.get("text") or "").strip()
    if not text and message.get("attached_file_id"):
        text = "Вложение"
    if len(text) > 56:
        text = f"{text[:55]}…"
    return text or "Сообщение"


def _preview_time(message: dict | None) -> str:
    if not message:
        return "—"
    raw = str(message.get("created_at") or "")
    if not raw:
        return "—"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%H:%M")
    except Exception:
        return "—"
