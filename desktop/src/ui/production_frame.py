"""Контейнер модулей производства: вкладки Брак/Схемы/Ежедневный отчёт.

Отображаемые вкладки зависят от роли пользователя:
- admin       — все вкладки + экспорт;
- worker      — Брак и Ежедневный отчёт;
- constructor — Правки в схемах и Брак (просмотр);
- manager/user — по умолчанию считаются worker.
"""
from __future__ import annotations

from typing import Any, Callable

import customtkinter as ctk

from src.core.api_client import ApiClient
from src.ui.daily_reports_tab import DailyReportsTab
from src.ui.defects_tab import DefectsTab
from src.ui.schemes_tab import SchemesTab
from src.ui.theme import (
    BG,
    BG_CARD,
    BG_ELEVATED,
    CORNER_RADIUS,
    FONT_FAMILY,
    FONT_SIZE_HEADING,
    FONT_SIZE_SMALL,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class ProductionFrame(ctk.CTkFrame):
    """Экран производственных модулей."""

    def __init__(
        self,
        master: Any,
        api: ApiClient,
        current_user: dict,
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._me = current_user
        self._on_close = on_close
        self._role = str(current_user.get("role") or "worker")
        self._build_ui()

    def _available_tabs(self) -> list[str]:
        if self._role == "admin":
            return ["Брак", "Схемы", "Ежедневный отчёт"]
        if self._role == "constructor":
            return ["Схемы", "Брак"]
        return ["Брак", "Ежедневный отчёт"]

    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color=BG)
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(14, 6))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Производство",
            font=(FONT_FAMILY, FONT_SIZE_HEADING + 2, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text=f"Роль: {self._role}",
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
            text_color=TEXT_SECONDARY,
        ).grid(row=0, column=1, sticky="e", padx=8)
        ctk.CTkButton(
            header,
            text="Назад в чат",
            fg_color=BG_CARD,
            hover_color=BG_ELEVATED,
            corner_radius=CORNER_RADIUS,
            command=self._on_close,
            width=140,
        ).grid(row=0, column=2, sticky="e")

        self._tabview = ctk.CTkTabview(
            self, fg_color=BG_CARD, segmented_button_fg_color=BG_ELEVATED
        )
        self._tabview.grid(row=1, column=0, sticky="nsew", padx=20, pady=(0, 12))

        for name in self._available_tabs():
            tab = self._tabview.add(name)
            tab.grid_rowconfigure(0, weight=1)
            tab.grid_columnconfigure(0, weight=1)
            if name == "Брак":
                DefectsTab(tab, api=self._api, current_user=self._me).grid(
                    row=0, column=0, sticky="nsew"
                )
            elif name == "Схемы":
                SchemesTab(tab, api=self._api, current_user=self._me).grid(
                    row=0, column=0, sticky="nsew"
                )
            elif name == "Ежедневный отчёт":
                DailyReportsTab(tab, api=self._api, current_user=self._me).grid(
                    row=0, column=0, sticky="nsew"
                )
