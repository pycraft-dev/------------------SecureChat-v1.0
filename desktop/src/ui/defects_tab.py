"""Вкладка модуля "Брак" для desktop-клиента."""
from __future__ import annotations

import logging
import threading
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

_STATUS_LABEL = {
    "new": "Новая",
    "in_progress": "В работе",
    "resolved": "Решена",
    "rejected": "Отклонена",
}
_STATUS_FILTER_ALL = "Все"
_STATUS_FILTER_VALUES = [_STATUS_FILTER_ALL] + list(_STATUS_LABEL.values())
_STATUS_VALUE_BY_LABEL = {v: k for k, v in _STATUS_LABEL.items()}


class DefectsTab(ctk.CTkFrame):
    """Список заявок + форма создания + карточка выбранной заявки."""

    def __init__(self, master: Any, api: ApiClient, current_user: dict) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._me = current_user
        self._role = str(current_user.get("role") or "worker")
        self._defects: list[dict] = []
        self._selected: dict | None = None
        self._photo_file_id: int | None = None
        self._photo_name: str = ""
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
        self._workshop_filter = ctk.CTkEntry(filter_bar, placeholder_text="Участок")
        self._workshop_filter.pack(side="left", padx=(0, 8))
        enable_clipboard_bindings(self._workshop_filter)
        ctk.CTkButton(
            filter_bar, text="Обновить", fg_color=BG_ELEVATED, hover_color=BG_CARD, command=self._reload
        ).pack(side="left")
        if self._role == "admin":
            ctk.CTkButton(
                filter_bar,
                text="Экспорт xlsx",
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                command=lambda: self._export("xlsx"),
            ).pack(side="right", padx=(0, 6))
            ctk.CTkButton(
                filter_bar,
                text="Экспорт pdf",
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                command=lambda: self._export("pdf"),
            ).pack(side="right", padx=(0, 6))

        left = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        left.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=4)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            left, text="Заявки", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self._list = ctk.CTkScrollableFrame(left, fg_color=BG_CARD)
        self._list.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)

        right = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        right.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=4)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self._detail_title = ctk.CTkLabel(
            right,
            text="Создать заявку по браку" if self._role != "constructor" else "Выберите заявку",
            font=(FONT_FAMILY, FONT_SIZE_HEADING, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self._detail_title.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self._detail_scroll = ctk.CTkScrollableFrame(right, fg_color=BG_CARD)
        self._detail_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 8))
        self._render_create_form_or_empty()

        self._status = ctk.CTkLabel(
            self, text="", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._status.grid(row=2, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 6))

    def _set_status(self, text: str, ok: bool = True) -> None:
        self._status.configure(text=text, text_color=SUCCESS if ok else DANGER)

    def _reload(self) -> None:
        status_label = self._status_filter.get()
        workshop = self._workshop_filter.get().strip() or None
        params = {"workshop": workshop}
        if status_label and status_label != _STATUS_FILTER_ALL:
            params["status"] = _STATUS_VALUE_BY_LABEL.get(status_label, status_label)

        def worker() -> None:
            try:
                items = self._api.list_defects(**params)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._defects = items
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
        if not self._defects:
            ctk.CTkLabel(
                self._list, text="Заявок нет", text_color=TEXT_SECONDARY,
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(padx=8, pady=8)
            return
        for defect in self._defects:
            text = (
                f"#{defect['id']} · {_STATUS_LABEL.get(defect.get('status'), defect.get('status'))}\n"
                f"{(defect.get('author_display_name') or defect.get('author_login') or '—')}\n"
                f"{defect.get('workshop') or '—'} · "
                f"{(defect.get('description') or '')[:60]}"
            )
            btn = ctk.CTkButton(
                self._list, text=text, anchor="w",
                fg_color=BG_ELEVATED, hover_color=BG,
                corner_radius=CORNER_RADIUS, height=66,
                command=lambda d=defect: self._open(d),
            )
            btn.pack(fill="x", padx=6, pady=3)

    def _open(self, defect: dict) -> None:
        self._selected = defect

        def worker() -> None:
            try:
                detail = self._api.get_defect(defect["id"])
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._render_detail(detail))

        threading.Thread(target=worker, daemon=True).start()

    def _render_detail(self, detail: dict) -> None:
        self._selected = detail["defect"]
        comments = detail.get("comments", [])
        for child in self._detail_scroll.winfo_children():
            child.destroy()
        defect = self._selected
        self._detail_title.configure(text=f"Заявка #{defect['id']}")

        card = ctk.CTkFrame(self._detail_scroll, fg_color=BG_ELEVATED, corner_radius=CORNER_RADIUS)
        card.pack(fill="x", padx=4, pady=(6, 4))
        ctk.CTkLabel(
            card,
            text=(
                f"Статус: {_STATUS_LABEL.get(defect['status'], defect['status'])}  ·  "
                f"Участок: {defect.get('workshop') or '—'}\n"
                f"Автор: {defect.get('author_display_name') or defect.get('author_login')}\n"
                f"Создано: {defect.get('created_at', '')[:16]}"
            ),
            text_color=TEXT_PRIMARY,
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=10, pady=(6, 4))
        ctk.CTkLabel(
            card, text=defect.get("description") or "",
            text_color=TEXT_PRIMARY, anchor="w", justify="left", wraplength=520,
            font=(FONT_FAMILY, FONT_SIZE_BODY),
        ).pack(fill="x", padx=10, pady=(4, 8))

        photo_id = defect.get("photo_file_id")
        if photo_id:
            ctk.CTkButton(
                card, text=f"Скачать фото #{photo_id}",
                fg_color=BG_CARD, hover_color=BG,
                command=lambda fid=int(photo_id): self._download_file(fid),
            ).pack(anchor="w", padx=10, pady=(0, 8))

        if self._role in {"admin", "worker", "constructor"}:
            status_row = ctk.CTkFrame(card, fg_color=BG_ELEVATED)
            status_row.pack(fill="x", padx=10, pady=(4, 8))
            ctk.CTkLabel(status_row, text="Сменить статус:", text_color=TEXT_SECONDARY).pack(side="left")
            new_status = ctk.CTkOptionMenu(
                status_row, values=list(_STATUS_LABEL.values())
            )
            new_status.set(_STATUS_LABEL.get(defect["status"], defect["status"]))
            new_status.pack(side="left", padx=(8, 6))
            ctk.CTkButton(
                status_row,
                text="Применить",
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                command=lambda var=new_status: self._change_status(
                    _STATUS_VALUE_BY_LABEL.get(var.get(), var.get())
                ),
            ).pack(side="left")

        ctk.CTkLabel(
            self._detail_scroll, text="Комментарии",
            font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=8, pady=(8, 2))

        if not comments:
            ctk.CTkLabel(
                self._detail_scroll, text="Пока нет комментариев",
                text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(anchor="w", padx=12, pady=2)
        for comment in comments:
            row = ctk.CTkFrame(self._detail_scroll, fg_color=BG_ELEVATED, corner_radius=CORNER_RADIUS)
            row.pack(fill="x", padx=4, pady=3)
            ctk.CTkLabel(
                row,
                text=(
                    f"{comment.get('created_at', '')[:16]}  "
                    f"{(comment.get('status_change') or '').upper()}"
                ),
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
                text_color=TEXT_SECONDARY,
                anchor="w",
            ).pack(anchor="w", padx=10, pady=(6, 0))
            ctk.CTkLabel(
                row, text=comment.get("text") or "", text_color=TEXT_PRIMARY,
                anchor="w", justify="left", wraplength=520, font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(anchor="w", padx=10, pady=(2, 8))
            shot = comment.get("screenshot_file_id")
            if shot:
                ctk.CTkButton(
                    row, text=f"Скачать скрин #{shot}", fg_color=BG_CARD, hover_color=BG,
                    command=lambda fid=int(shot): self._download_file(fid),
                ).pack(anchor="w", padx=10, pady=(0, 8))

        form = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        form.pack(fill="x", padx=4, pady=(10, 8))
        ctk.CTkLabel(form, text="Новый комментарий:", text_color=TEXT_PRIMARY).pack(anchor="w", padx=6, pady=(2, 2))
        self._comment_box = ctk.CTkTextbox(form, height=80, fg_color=BG, corner_radius=CORNER_RADIUS)
        self._comment_box.pack(fill="x", padx=6, pady=4)
        enable_clipboard_bindings(self._comment_box)
        ctk.CTkButton(
            form, text="Добавить комментарий", fg_color=ACCENT, hover_color=ACCENT_HOVER,
            command=self._add_comment,
        ).pack(anchor="w", padx=6, pady=(4, 6))

    def _render_create_form_or_empty(self) -> None:
        for child in self._detail_scroll.winfo_children():
            child.destroy()
        if self._role == "constructor":
            ctk.CTkLabel(
                self._detail_scroll, text="Конструктор просматривает заявки из списка слева.",
                text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(anchor="w", padx=8, pady=8)
            return
        self._detail_title.configure(text="Создать заявку по браку")

        form = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        form.pack(fill="x", padx=4, pady=(2, 4))
        ctk.CTkLabel(form, text="Описание *", text_color=TEXT_PRIMARY).pack(anchor="w", padx=8, pady=(4, 2))
        self._desc = ctk.CTkTextbox(form, height=120, fg_color=BG, corner_radius=CORNER_RADIUS)
        self._desc.pack(fill="x", padx=8, pady=(0, 6))
        enable_clipboard_bindings(self._desc)

        ws_row = ctk.CTkFrame(form, fg_color=BG_CARD)
        ws_row.pack(fill="x", padx=8, pady=2)
        ctk.CTkLabel(ws_row, text="Участок / цех:", text_color=TEXT_SECONDARY).pack(side="left")
        self._workshop = ctk.CTkEntry(ws_row, width=220)
        self._workshop.pack(side="left", padx=8)
        enable_clipboard_bindings(self._workshop)

        photo_row = ctk.CTkFrame(form, fg_color=BG_CARD)
        photo_row.pack(fill="x", padx=8, pady=2)
        self._photo_label = ctk.CTkLabel(
            photo_row, text="Фото не выбрано *", text_color=DANGER, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._photo_label.pack(side="left")
        ctk.CTkButton(
            photo_row, text="Обзор...", fg_color=BG_ELEVATED, hover_color=BG_CARD,
            command=self._pick_photo,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            form, text="Создать", fg_color=ACCENT, hover_color=ACCENT_HOVER,
            command=self._create_defect,
        ).pack(anchor="e", padx=8, pady=(8, 6))

    def _pick_photo(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Выберите фото брака",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.gif"), ("Все файлы", "*.*")],
        )
        if not path_str:
            return
        path = Path(path_str)
        if not path.exists():
            self._set_status("Файл не найден", ok=False)
            return
        self._set_status("Загрузка фото...")

        def worker() -> None:
            try:
                info = self._api.upload_file(path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._photo_file_id = int(info["id"])
            self._photo_name = info.get("original_name") or path.name
            self.after(0, lambda: self._photo_label.configure(
                text=f"Фото: {self._photo_name} (#{self._photo_file_id})", text_color=SUCCESS
            ))
            self.after(0, lambda: self._set_status("Фото загружено"))

        threading.Thread(target=worker, daemon=True).start()

    def _create_defect(self) -> None:
        description = self._desc.get("1.0", "end").strip()
        if not description:
            self._set_status("Введите описание", ok=False)
            return
        if not self._photo_file_id:
            self._set_status("Загрузите фото (обязательно)", ok=False)
            return
        workshop = self._workshop.get().strip()

        def worker() -> None:
            try:
                self._api.create_defect(
                    description=description,
                    photo_file_id=int(self._photo_file_id or 0),
                    workshop=workshop,
                )
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._photo_file_id = None
            self._photo_name = ""
            self.after(0, lambda: self._set_status("Заявка создана"))
            self.after(0, self._reload)
            self.after(0, self._render_create_form_or_empty)

        threading.Thread(target=worker, daemon=True).start()

    def _change_status(self, new_status: str) -> None:
        if self._selected is None:
            return
        defect_id = int(self._selected["id"])

        def worker() -> None:
            try:
                self._api.update_defect(defect_id, status=new_status)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Статус обновлён"))
            self.after(0, self._reload)
            self.after(0, lambda: self._open({"id": defect_id}))

        threading.Thread(target=worker, daemon=True).start()

    def _add_comment(self) -> None:
        if self._selected is None:
            return
        text = self._comment_box.get("1.0", "end").strip()
        if not text:
            self._set_status("Комментарий пустой", ok=False)
            return
        defect_id = int(self._selected["id"])

        def worker() -> None:
            try:
                self._api.add_defect_comment(defect_id, text=text)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Комментарий добавлен"))
            self.after(0, lambda: self._open({"id": defect_id}))

        threading.Thread(target=worker, daemon=True).start()

    def _download_file(self, file_id: int) -> None:
        save_to = filedialog.asksaveasfilename(
            title="Сохранить файл", initialfile=f"file_{file_id}"
        )
        if not save_to:
            return
        path = Path(save_to)

        def worker() -> None:
            try:
                self._api.download_file(file_id, path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status(f"Сохранено: {path.name}"))

        threading.Thread(target=worker, daemon=True).start()

    def _export(self, fmt: str) -> None:
        save_to = filedialog.asksaveasfilename(
            title=f"Экспорт заявок ({fmt})",
            defaultextension=f".{fmt}",
            initialfile=f"defects.{fmt}",
            filetypes=[(fmt.upper(), f"*.{fmt}")],
        )
        if not save_to:
            return
        path = Path(save_to)
        self._set_status(f"Формирование {fmt}...")

        def worker() -> None:
            try:
                self._api.export("defects", fmt, path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status(f"Экспорт сохранён: {path.name}"))

        threading.Thread(target=worker, daemon=True).start()
