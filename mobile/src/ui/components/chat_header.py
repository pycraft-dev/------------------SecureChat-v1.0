"""Telegram-подобный заголовок экрана чата."""
from __future__ import annotations

from typing import Callable

from kivymd.uix.toolbar import MDTopAppBar


def build_chat_header(
    *,
    title: str,
    subtitle: str,
    on_back: Callable[[], None],
    on_info: Callable[[], None],
) -> MDTopAppBar:
    """Построить верхний бар чата."""
    return MDTopAppBar(
        title=f"{title}  ·  {subtitle}",
        left_action_items=[["arrow-left", lambda _x: on_back()]],
        right_action_items=[
            ["magnify", lambda _x: None],
            ["dots-vertical", lambda _x: on_info()],
        ],
    )
