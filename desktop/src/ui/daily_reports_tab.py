"""Вкладка "Ежедневный отчёт" для desktop-клиента."""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog
from typing import Any

import customtkinter as ctk

from src.core.api_client import ApiClient, ApiError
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

_logger = logging.getLogger(__name__)

_STATUS_LABEL = {"draft": "Черновик", "submitted": "Отправлен", "accepted": "Принят"}
_STATUS_FILTER_ALL = "Все"
_STATUS_FILTER_VALUES = [_STATUS_FILTER_ALL] + list(_STATUS_LABEL.values())
_STATUS_VALUE_BY_LABEL = {v: k for k, v in _STATUS_LABEL.items()}


class DailyReportsTab(ctk.CTkFrame):
    """Список отчётов + редактирование/отправка."""

    def __init__(self, master: Any, api: ApiClient, current_user: dict) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._me = current_user
        self._role = str(current_user.get("role") or "worker")
        self._reports: list[dict] = []
        self._editing: dict | None = None
        self._task_rows: list[tuple[ctk.CTkCheckBox, ctk.CTkEntry]] = []
        self._build_ui()
        self.after(150, self._reload)

    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=2)

        filter_bar = ctk.CTkFrame(self, fg_color=BG)
        filter_bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 4))
        self._status_filter = ctk.CTkOptionMenu(
            filter_bar, values=_STATUS_FILTER_VALUES,
            command=lambda _v: self._reload(),
        )
        self._status_filter.set(_STATUS_FILTER_ALL)
        self._status_filter.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            filter_bar, text="Обновить", fg_color=BG_ELEVATED, hover_color=BG_CARD, command=self._reload
        ).pack(side="left")
        if self._role == "admin":
            ctk.CTkButton(
                filter_bar, text="Экспорт xlsx", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=lambda: self._export("xlsx"),
            ).pack(side="right", padx=(0, 6))
            ctk.CTkButton(
                filter_bar, text="Экспорт pdf", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=lambda: self._export("pdf"),
            ).pack(side="right", padx=(0, 6))

        left = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        left.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=4)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            left, text="Отчёты", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self._list = ctk.CTkScrollableFrame(left, fg_color=BG_CARD)
        self._list.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)

        right = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        right.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=4)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self._detail_title = ctk.CTkLabel(
            right,
            text="Новый отчёт",
            font=(FONT_FAMILY, FONT_SIZE_HEADING, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self._detail_title.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self._detail_scroll = ctk.CTkScrollableFrame(right, fg_color=BG_CARD)
        self._detail_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 8))
        self._render_editor()

        self._status = ctk.CTkLabel(
            self, text="", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._status.grid(row=2, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 6))

    def _set_status(self, text: str, ok: bool = True) -> None:
        self._status.configure(text=text, text_color=SUCCESS if ok else DANGER)

    def _reload(self) -> None:
        status_label = self._status_filter.get()
        params: dict[str, Any] = {}
        if status_label and status_label != _STATUS_FILTER_ALL:
            params["status"] = _STATUS_VALUE_BY_LABEL.get(status_label, status_label)

        def worker() -> None:
            try:
                items = self._api.list_daily_reports(**params)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._reports = items
            self.after(0, self._render_list)

        threading.Thread(target=worker, daemon=True).start()

    def _render_list(self) -> None:
        for child in list(self._list.winfo_children()):
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                try:
                    child.pack_forget()
                except Exception:  # noqa: BLE001
                    pass
        if not self._reports:
            ctk.CTkLabel(
                self._list, text="Отчётов нет", text_color=TEXT_SECONDARY,
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(padx=8, pady=8)
            return
        for report in self._reports:
            tasks = report.get("tasks") or []
            done = sum(1 for t in tasks if isinstance(t, dict) and t.get("done"))
            text = (
                f"#{report['id']} · {report.get('report_date')}\n"
                f"{_STATUS_LABEL.get(report.get('status'), report.get('status'))} · "
                f"{done}/{len(tasks)} задач\n"
                f"{report.get('employee_login') or '—'}"
            )
            btn = ctk.CTkButton(
                self._list, text=text, anchor="w",
                fg_color=BG_ELEVATED, hover_color=BG,
                corner_radius=CORNER_RADIUS, height=70,
                command=lambda r=report: self._edit(r),
            )
            btn.pack(fill="x", padx=6, pady=3)

    def _edit(self, report: dict) -> None:
        self._editing = report
        self._detail_title.configure(text=f"Отчёт #{report['id']} от {report.get('report_date')}")
        self._render_editor(report)

    def _render_editor(self, report: dict | None = None) -> None:
        for child in self._detail_scroll.winfo_children():
            child.destroy()

        ctk.CTkLabel(
            self._detail_scroll, text="Дата отчёта (ГГГГ-ММ-ДД)", text_color=TEXT_PRIMARY
        ).pack(anchor="w", padx=8, pady=(4, 2))
        self._date_entry = ctk.CTkEntry(self._detail_scroll)
        self._date_entry.pack(fill="x", padx=8, pady=2)
        enable_clipboard_bindings(self._date_entry)
        default_date = (report.get("report_date") if report else None) or date.today().isoformat()
        self._date_entry.insert(0, default_date)

        ctk.CTkLabel(
            self._detail_scroll, text="Задачи / чек-лист", text_color=TEXT_PRIMARY,
            font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"),
        ).pack(anchor="w", padx=8, pady=(12, 4))

        self._tasks_frame = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        self._tasks_frame.pack(fill="x", padx=4, pady=2)
        self._task_rows = []

        for task in (report.get("tasks") if report else []) or []:
            self._add_task_row(
                text=str(task.get("text") or ""),
                done=bool(task.get("done")),
            )
        if not self._task_rows:
            self._add_task_row()

        btn_row = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        btn_row.pack(fill="x", padx=4, pady=(6, 8))
        ctk.CTkButton(
            btn_row, text="+ Задача", fg_color=BG_ELEVATED, hover_color=BG_CARD,
            command=lambda: self._add_task_row(),
        ).pack(side="left", padx=(4, 6))
        ctk.CTkButton(
            btn_row, text="Сохранить черновик", fg_color=ACCENT, hover_color=ACCENT_HOVER,
            command=self._save_draft,
        ).pack(side="left", padx=(4, 6))
        if report is not None and report.get("status") != "submitted":
            ctk.CTkButton(
                btn_row, text="Отправить", fg_color=SUCCESS, hover_color="#0b8a67",
                command=self._submit,
            ).pack(side="left", padx=(4, 6))

    def _add_task_row(self, *, text: str = "", done: bool = False) -> None:
        row = ctk.CTkFrame(self._tasks_frame, fg_color=BG_CARD)
        row.pack(fill="x", padx=4, pady=2)
        cb = ctk.CTkCheckBox(row, text="")
        if done:
            cb.select()
        cb.pack(side="left", padx=(4, 4))
        entry = ctk.CTkEntry(row, placeholder_text="Описание задачи", width=400)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        if text:
            entry.insert(0, text)
        enable_clipboard_bindings(entry)
        self._task_rows.append((cb, entry))

    def _collect_tasks(self) -> list[dict]:
        result: list[dict] = []
        for cb, entry in self._task_rows:
            text = entry.get().strip()
            if not text:
                continue
            result.append({"text": text, "done": bool(cb.get())})
        return result

    def _save_draft(self) -> None:
        date_str = self._date_entry.get().strip()
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            self._set_status("Дата в формате ГГГГ-ММ-ДД", ok=False)
            return
        tasks = self._collect_tasks()
        if not tasks:
            self._set_status("Добавьте хотя бы одну задачу", ok=False)
            return

        def worker() -> None:
            try:
                report = self._api.upsert_daily_report(report_date=date_str, tasks=tasks)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._editing = report
            self.after(0, lambda: self._set_status("Черновик сохранён"))
            self.after(0, self._reload)
            self.after(0, lambda r=report: self._edit(r))

        threading.Thread(target=worker, daemon=True).start()

    def _submit(self) -> None:
        if self._editing is None:
            self._set_status("Сначала сохраните черновик", ok=False)
            return
        report_id = int(self._editing["id"])

        def worker() -> None:
            try:
                self._api.update_daily_report(report_id, tasks=self._collect_tasks())
                report = self._api.submit_daily_report(report_id)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._editing = report
            self.after(0, lambda: self._set_status("Отчёт отправлен"))
            self.after(0, self._reload)
            self.after(0, lambda r=report: self._edit(r))

        threading.Thread(target=worker, daemon=True).start()

    def _export(self, fmt: str) -> None:
        save_to = filedialog.asksaveasfilename(
            title=f"Экспорт отчётов ({fmt})",
            defaultextension=f".{fmt}",
            initialfile=f"daily_reports.{fmt}",
            filetypes=[(fmt.upper(), f"*.{fmt}")],
        )
        if not save_to:
            return
        path = Path(save_to)
        self._set_status(f"Формирование {fmt}...")

        def worker() -> None:
            try:
                self._api.export("daily-reports", fmt, path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status(f"Экспорт сохранён: {path.name}"))

        threading.Thread(target=worker, daemon=True).start()
