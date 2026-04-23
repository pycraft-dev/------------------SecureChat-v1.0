"""Экран производственных модулей: Брак / Схемы / Ежедневный отчёт.

Отображает вкладки согласно роли пользователя. Отправки защищены
offline-очередью: при сбое сети запись сохраняется локально и
синхронизируется фоном при восстановлении.
"""
from __future__ import annotations

import logging
import threading
from datetime import date
from pathlib import Path
from typing import Any, Callable

from kivy.clock import mainthread
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDFlatButton, MDRaisedButton
from kivymd.uix.label import MDLabel
from kivymd.uix.list import MDList, OneLineListItem, ThreeLineListItem
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.tab import MDTabs, MDTabsBase
from kivymd.uix.textfield import MDTextField
from kivymd.uix.toolbar import MDTopAppBar

from src.core.api_client import ApiClient, ApiError
from src.core.offline_queue import QueueItem, get_queue

_logger = logging.getLogger(__name__)


class _Tab(MDBoxLayout, MDTabsBase):
    """Базовый контейнер для вкладки KivyMD."""


class ProductionScreen(MDScreen):
    """Экран производственных модулей."""

    def __init__(
        self,
        api: ApiClient,
        current_user: dict,
        on_close: Callable[[], None],
        **kwargs: Any,
    ) -> None:
        super().__init__(name="production", **kwargs)
        self._api = api
        self._me = current_user
        self._on_close = on_close
        self._role = str(current_user.get("role") or "worker")
        self._queue = get_queue()
        self._defects: list[dict] = []
        self._schemes: list[dict] = []
        self._reports: list[dict] = []
        self._build()
        self._queue.start_sync_loop(sync_fn=self._sync_item, interval=30.0)

    def _build(self) -> None:
        root = MDBoxLayout(orientation="vertical")
        self.add_widget(root)
        root.add_widget(
            MDTopAppBar(
                title="Производство",
                left_action_items=[["arrow-left", lambda _x: self._on_close()]],
                right_action_items=[["refresh", lambda _x: self._refresh()]],
            )
        )

        self._tabs = MDTabs()
        root.add_widget(self._tabs)

        available = self._available_tabs()
        if "Брак" in available:
            self._tab_defects = _Tab(orientation="vertical", title="Брак")
            self._tabs.add_widget(self._tab_defects)
            self._build_defects(self._tab_defects)
        if "Схемы" in available:
            self._tab_schemes = _Tab(orientation="vertical", title="Схемы")
            self._tabs.add_widget(self._tab_schemes)
            self._build_schemes(self._tab_schemes)
        if "Отчёт" in available:
            self._tab_reports = _Tab(orientation="vertical", title="Отчёт")
            self._tabs.add_widget(self._tab_reports)
            self._build_reports(self._tab_reports)

        self._status = MDLabel(
            text="",
            halign="center",
            theme_text_color="Hint",
            size_hint_y=None,
            height=dp(28),
        )
        root.add_widget(self._status)
        self._update_queue_status()
        self._refresh()

    def _available_tabs(self) -> list[str]:
        if self._role == "admin":
            return ["Брак", "Схемы", "Отчёт"]
        if self._role == "constructor":
            return ["Схемы", "Брак"]
        return ["Брак", "Отчёт"]

    @mainthread
    def _set_status(self, text: str, *, error: bool = False) -> None:
        self._status.text = text
        self._status.theme_text_color = "Error" if error else "Hint"

    def _update_queue_status(self) -> None:
        count = self._queue.count()
        if count:
            self._set_status(f"Ожидает синхронизации: {count}")
        else:
            self._set_status("")

    # ------------------------------------------------------------------
    #  Вкладка "Брак"
    # ------------------------------------------------------------------

    def _build_defects(self, tab: _Tab) -> None:
        if self._role != "constructor":
            form = MDBoxLayout(
                orientation="vertical", padding=dp(12), spacing=dp(8),
                size_hint_y=None, adaptive_height=True,
            )
            self._defect_description = MDTextField(
                hint_text="Описание брака *", multiline=True, mode="rectangle"
            )
            self._defect_workshop = MDTextField(hint_text="Участок / цех", mode="rectangle")
            self._defect_photo_label = MDLabel(
                text="Фото не выбрано (ID файла)", theme_text_color="Hint", adaptive_height=True
            )
            self._defect_photo_id = MDTextField(
                hint_text="ID загруженного фото", mode="rectangle", input_filter="int"
            )
            form.add_widget(self._defect_description)
            form.add_widget(self._defect_workshop)
            form.add_widget(self._defect_photo_label)
            form.add_widget(self._defect_photo_id)
            form.add_widget(
                MDRaisedButton(
                    text="Создать заявку",
                    on_release=lambda *_: self._create_defect(),
                    size_hint_x=1,
                )
            )
            tab.add_widget(form)

        scroll = MDScrollView()
        self._defects_list = MDList()
        scroll.add_widget(self._defects_list)
        tab.add_widget(scroll)

    def _create_defect(self) -> None:
        text = (self._defect_description.text or "").strip()
        try:
            photo_id = int(self._defect_photo_id.text or "0")
        except ValueError:
            photo_id = 0
        workshop = (self._defect_workshop.text or "").strip()
        if not text or photo_id <= 0:
            self._set_status("Описание и ID фото обязательны", error=True)
            return

        def worker() -> None:
            try:
                self._api.create_defect(
                    description=text, photo_file_id=photo_id, workshop=workshop
                )
                self._set_status("Заявка создана")
            except ApiError as exc:
                self._queue.enqueue(
                    "defect",
                    {"description": text, "photo_file_id": photo_id, "workshop": workshop},
                )
                self._set_status(f"Нет сети — сохранено в очереди ({exc})", error=False)
            finally:
                self._update_queue_status()
                self._refresh_defects()

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_defects(self) -> None:
        def worker() -> None:
            try:
                items = self._api.list_defects()
            except ApiError:
                return
            self._defects = items
            self._render_defects()

        threading.Thread(target=worker, daemon=True).start()

    @mainthread
    def _render_defects(self) -> None:
        if not hasattr(self, "_defects_list"):
            return
        self._defects_list.clear_widgets()
        for d in self._defects:
            title = f"#{d['id']} · {d.get('status')}"
            secondary = d.get("workshop") or "—"
            tertiary = (d.get("description") or "")[:80]
            item = ThreeLineListItem(text=title, secondary_text=secondary, tertiary_text=tertiary)
            self._defects_list.add_widget(item)
        if not self._defects:
            self._defects_list.add_widget(OneLineListItem(text="Заявок нет"))

    # ------------------------------------------------------------------
    #  Вкладка "Схемы" (просмотр / фильтры)
    # ------------------------------------------------------------------

    def _build_schemes(self, tab: _Tab) -> None:
        scroll = MDScrollView()
        self._schemes_list = MDList()
        scroll.add_widget(self._schemes_list)
        tab.add_widget(scroll)

    def _refresh_schemes(self) -> None:
        def worker() -> None:
            try:
                items = self._api.list_schemes()
            except ApiError:
                return
            self._schemes = items
            self._render_schemes()

        threading.Thread(target=worker, daemon=True).start()

    @mainthread
    def _render_schemes(self) -> None:
        if not hasattr(self, "_schemes_list"):
            return
        self._schemes_list.clear_widgets()
        for s in self._schemes:
            title = f"#{s['id']} · {s.get('title')}"
            secondary = f"v{s.get('current_version', 1)} · {s.get('approval_status')}"
            tertiary = s.get("workshop") or "—"
            self._schemes_list.add_widget(
                ThreeLineListItem(text=title, secondary_text=secondary, tertiary_text=tertiary)
            )
        if not self._schemes:
            self._schemes_list.add_widget(OneLineListItem(text="Правок нет"))

    # ------------------------------------------------------------------
    #  Вкладка "Ежедневный отчёт"
    # ------------------------------------------------------------------

    def _build_reports(self, tab: _Tab) -> None:
        form = MDBoxLayout(
            orientation="vertical", padding=dp(12), spacing=dp(8),
            size_hint_y=None, adaptive_height=True,
        )
        self._report_date = MDTextField(
            hint_text="Дата отчёта (ГГГГ-ММ-ДД)",
            text=date.today().isoformat(),
            mode="rectangle",
        )
        self._report_task = MDTextField(
            hint_text="Задача (нажмите 'Добавить' для нескольких)",
            mode="rectangle",
        )
        self._tasks: list[str] = []
        self._tasks_label = MDLabel(text="Задач: 0", adaptive_height=True, theme_text_color="Hint")
        form.add_widget(self._report_date)
        form.add_widget(self._report_task)
        form.add_widget(self._tasks_label)
        row = MDBoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(
            MDFlatButton(text="Добавить задачу", on_release=lambda *_: self._add_task())
        )
        row.add_widget(
            MDRaisedButton(text="Сохранить отчёт", on_release=lambda *_: self._save_report())
        )
        form.add_widget(row)
        tab.add_widget(form)

        scroll = MDScrollView()
        self._reports_list = MDList()
        scroll.add_widget(self._reports_list)
        tab.add_widget(scroll)

    def _add_task(self) -> None:
        text = (self._report_task.text or "").strip()
        if not text:
            return
        self._tasks.append(text)
        self._report_task.text = ""
        self._tasks_label.text = f"Задач: {len(self._tasks)}"

    def _save_report(self) -> None:
        date_str = (self._report_date.text or "").strip()
        tasks = [{"text": t, "done": False} for t in self._tasks]
        if not tasks:
            self._set_status("Добавьте хотя бы одну задачу", error=True)
            return

        def worker() -> None:
            try:
                self._api.upsert_daily_report(report_date=date_str, tasks=tasks)
                self._set_status("Отчёт сохранён")
            except ApiError as exc:
                self._queue.enqueue("daily_report", {"report_date": date_str, "tasks": tasks})
                self._set_status(f"Нет сети — сохранено в очереди ({exc})", error=False)
            finally:
                self._tasks = []
                self._tasks_label.text = "Задач: 0"
                self._update_queue_status()
                self._refresh_reports()

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_reports(self) -> None:
        def worker() -> None:
            try:
                items = self._api.list_daily_reports()
            except ApiError:
                return
            self._reports = items
            self._render_reports()

        threading.Thread(target=worker, daemon=True).start()

    @mainthread
    def _render_reports(self) -> None:
        if not hasattr(self, "_reports_list"):
            return
        self._reports_list.clear_widgets()
        for r in self._reports:
            tasks = r.get("tasks") or []
            done = sum(1 for t in tasks if isinstance(t, dict) and t.get("done"))
            title = f"#{r['id']} · {r.get('report_date')}"
            secondary = f"{r.get('status')} · {done}/{len(tasks)}"
            self._reports_list.add_widget(
                ThreeLineListItem(
                    text=title,
                    secondary_text=secondary,
                    tertiary_text=(r.get("employee_login") or "—"),
                )
            )
        if not self._reports:
            self._reports_list.add_widget(OneLineListItem(text="Отчётов нет"))

    def _refresh(self) -> None:
        if self._role == "admin" or self._role == "worker" or self._role == "constructor":
            self._refresh_defects()
        if self._role in ("admin", "constructor"):
            self._refresh_schemes()
        if self._role in ("admin", "worker", "constructor"):
            self._refresh_reports()
        self._update_queue_status()

    def _sync_item(self, item: QueueItem) -> bool:
        """Попробовать отправить одну запись из очереди на сервер."""
        try:
            if item.kind == "defect":
                self._api.create_defect(
                    description=item.payload.get("description", ""),
                    photo_file_id=int(item.payload.get("photo_file_id") or 0),
                    workshop=item.payload.get("workshop") or "",
                )
            elif item.kind == "daily_report":
                self._api.upsert_daily_report(
                    report_date=item.payload.get("report_date"),
                    tasks=item.payload.get("tasks") or [],
                )
            else:
                _logger.warning("unknown kind in queue: %s", item.kind)
                return False
            return True
        except ApiError:
            return False
