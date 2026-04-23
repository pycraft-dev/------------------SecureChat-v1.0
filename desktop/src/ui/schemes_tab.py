"""Вкладка модуля "Правки в схемах" для desktop-клиента."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from tkinter import filedialog
from typing import Any

import customtkinter as ctk

from src.core.api_client import ApiClient, ApiError
from src.ui.clipboard_bindings import enable_clipboard_bindings
from src.ui.pdf_viewer import PdfViewerFrame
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

_APPROVAL_LABEL = {
    "draft": "Черновик",
    "pending": "На согласовании",
    "approved": "Утверждена",
    "rejected": "Отклонена",
}
_APPROVAL_FILTER_ALL = "Все"
_APPROVAL_FILTER_VALUES = [_APPROVAL_FILTER_ALL] + list(_APPROVAL_LABEL.values())
_APPROVAL_VALUE_BY_LABEL = {v: k for k, v in _APPROVAL_LABEL.items()}


class SchemesTab(ctk.CTkFrame):
    """Список правок и форма создания/просмотра."""

    def __init__(self, master: Any, api: ApiClient, current_user: dict) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._me = current_user
        self._role = str(current_user.get("role") or "worker")
        self._schemes: list[dict] = []
        self._selected: dict | None = None
        self._attached_file_id: int | None = None
        self._attached_file_name: str = ""
        self._viewer_overlay: PdfViewerFrame | None = None
        self._build_ui()
        self.after(150, self._reload)

    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=2)

        filter_bar = ctk.CTkFrame(self, fg_color=BG)
        filter_bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 4))
        self._status_filter = ctk.CTkOptionMenu(
            filter_bar, values=_APPROVAL_FILTER_VALUES,
            command=lambda _v: self._reload(),
        )
        self._status_filter.set(_APPROVAL_FILTER_ALL)
        self._status_filter.pack(side="left", padx=(0, 8))
        self._workshop_filter = ctk.CTkEntry(filter_bar, placeholder_text="Участок")
        self._workshop_filter.pack(side="left", padx=(0, 8))
        enable_clipboard_bindings(self._workshop_filter)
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
            left, text="Правки", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self._list = ctk.CTkScrollableFrame(left, fg_color=BG_CARD)
        self._list.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)

        right = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        right.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=4)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self._detail_title = ctk.CTkLabel(
            right,
            text="Создать правку схемы" if self._role in {"admin", "constructor"} else "Выберите правку",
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
        if status_label and status_label != _APPROVAL_FILTER_ALL:
            params["approval_status"] = _APPROVAL_VALUE_BY_LABEL.get(status_label, status_label)

        def worker() -> None:
            try:
                items = self._api.list_schemes(**params)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._schemes = items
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
        if not self._schemes:
            ctk.CTkLabel(
                self._list, text="Правок нет", text_color=TEXT_SECONDARY,
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(padx=8, pady=8)
            return
        for scheme in self._schemes:
            text = (
                f"#{scheme['id']} · v{scheme.get('current_version', 1)} · "
                f"{_APPROVAL_LABEL.get(scheme['approval_status'], scheme['approval_status'])}\n"
                f"{scheme.get('title')}\n"
                f"{scheme.get('constructor_login') or '—'} · {scheme.get('workshop') or '—'}"
            )
            btn = ctk.CTkButton(
                self._list, text=text, anchor="w",
                fg_color=BG_ELEVATED, hover_color=BG,
                corner_radius=CORNER_RADIUS, height=72,
                command=lambda s=scheme: self._open(s),
            )
            btn.pack(fill="x", padx=6, pady=3)

    def _open(self, scheme: dict) -> None:
        self._selected = scheme
        self._detail_title.configure(text=f"Правка #{scheme['id']}")
        for child in self._detail_scroll.winfo_children():
            child.destroy()
        card = ctk.CTkFrame(self._detail_scroll, fg_color=BG_ELEVATED, corner_radius=CORNER_RADIUS)
        card.pack(fill="x", padx=4, pady=6)
        ctk.CTkLabel(
            card,
            text=(
                f"{scheme.get('title')}\n"
                f"Участок: {scheme.get('workshop') or '—'}  ·  Версия: {scheme.get('current_version', 1)}\n"
                f"Статус: {_APPROVAL_LABEL.get(scheme['approval_status'], scheme['approval_status'])}\n"
                f"Конструктор: {scheme.get('constructor_login') or '—'}"
            ),
            text_color=TEXT_PRIMARY, anchor="w", justify="left",
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
        ).pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(
            card, text=scheme.get("description") or "",
            text_color=TEXT_PRIMARY, anchor="w", justify="left", wraplength=520,
            font=(FONT_FAMILY, FONT_SIZE_BODY),
        ).pack(fill="x", padx=10, pady=(2, 6))
        if scheme.get("scheme_link"):
            ctk.CTkLabel(
                card, text=f"Ссылка: {scheme['scheme_link']}", text_color=TEXT_SECONDARY,
                font=(FONT_FAMILY, FONT_SIZE_SMALL), anchor="w",
            ).pack(anchor="w", padx=10, pady=(0, 4))
        if scheme.get("current_file_id"):
            file_id = int(scheme["current_file_id"])
            row = ctk.CTkFrame(card, fg_color=BG_ELEVATED)
            row.pack(fill="x", padx=10, pady=4)
            ctk.CTkButton(
                row, text=f"Открыть PDF/картинку #{file_id}",
                fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=lambda fid=file_id: self._open_viewer(fid),
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                row, text="Скачать", fg_color=BG_CARD, hover_color=BG,
                command=lambda fid=file_id: self._download_file(fid),
            ).pack(side="left")

        if self._role == "admin":
            approval_row = ctk.CTkFrame(card, fg_color=BG_ELEVATED)
            approval_row.pack(fill="x", padx=10, pady=(6, 8))
            ctk.CTkLabel(approval_row, text="Согласование:", text_color=TEXT_SECONDARY).pack(side="left")
            status_var = ctk.CTkOptionMenu(
                approval_row, values=list(_APPROVAL_LABEL.values())
            )
            status_var.set(_APPROVAL_LABEL.get(scheme["approval_status"], scheme["approval_status"]))
            status_var.pack(side="left", padx=8)
            ctk.CTkButton(
                approval_row, text="Применить", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=lambda var=status_var: self._change_approval(
                    _APPROVAL_VALUE_BY_LABEL.get(var.get(), var.get())
                ),
            ).pack(side="left")

        ctk.CTkLabel(
            self._detail_scroll, text="Версии", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=8, pady=(8, 2))
        self._versions_container = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        self._versions_container.pack(fill="x", padx=6, pady=(0, 8))
        self._load_versions(int(scheme["id"]))

        if self._role in {"admin", "constructor"}:
            add_form = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
            add_form.pack(fill="x", padx=4, pady=(6, 12))
            ctk.CTkLabel(add_form, text="Добавить новую версию", text_color=TEXT_PRIMARY).pack(anchor="w", padx=8, pady=(2, 4))
            self._v_notes = ctk.CTkTextbox(add_form, height=60, fg_color=BG, corner_radius=CORNER_RADIUS)
            self._v_notes.pack(fill="x", padx=8, pady=(0, 4))
            enable_clipboard_bindings(self._v_notes)
            attach_row = ctk.CTkFrame(add_form, fg_color=BG_CARD)
            attach_row.pack(fill="x", padx=8, pady=2)
            self._v_file_label = ctk.CTkLabel(
                attach_row, text="Файл не выбран", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
            )
            self._v_file_label.pack(side="left")
            ctk.CTkButton(
                attach_row, text="Обзор...", fg_color=BG_ELEVATED, hover_color=BG_CARD,
                command=self._pick_version_file,
            ).pack(side="right", padx=4)
            ctk.CTkButton(
                add_form, text="Добавить версию", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                command=self._submit_version,
            ).pack(anchor="e", padx=8, pady=(4, 6))

    def _load_versions(self, scheme_id: int) -> None:
        def worker() -> None:
            try:
                versions = self._api.list_scheme_versions(scheme_id)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._render_versions(versions))

        threading.Thread(target=worker, daemon=True).start()

    def _render_versions(self, versions: list[dict]) -> None:
        for child in self._versions_container.winfo_children():
            child.destroy()
        if not versions:
            ctk.CTkLabel(
                self._versions_container, text="Нет версий", text_color=TEXT_SECONDARY,
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(anchor="w", padx=10, pady=4)
            return
        for v in versions:
            row = ctk.CTkFrame(self._versions_container, fg_color=BG_ELEVATED, corner_radius=CORNER_RADIUS)
            row.pack(fill="x", padx=4, pady=2)
            text = f"v{v['version_number']}  ·  {v.get('created_at', '')[:16]}  ·  {v.get('notes') or '—'}"
            ctk.CTkLabel(
                row, text=text, text_color=TEXT_PRIMARY, anchor="w",
                font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(side="left", padx=8, pady=4)
            if v.get("file_id"):
                ctk.CTkButton(
                    row, text="Открыть", fg_color=BG_CARD, hover_color=BG,
                    command=lambda fid=int(v["file_id"]): self._open_viewer(fid),
                ).pack(side="right", padx=4, pady=4)

    def _render_create_form_or_empty(self) -> None:
        for child in self._detail_scroll.winfo_children():
            child.destroy()
        if self._role not in {"admin", "constructor"}:
            ctk.CTkLabel(
                self._detail_scroll, text="Выберите правку из списка слева.",
                text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL),
            ).pack(anchor="w", padx=8, pady=8)
            return
        form = ctk.CTkFrame(self._detail_scroll, fg_color=BG_CARD)
        form.pack(fill="x", padx=4, pady=(2, 4))
        ctk.CTkLabel(form, text="Название *", text_color=TEXT_PRIMARY).pack(anchor="w", padx=8, pady=(4, 2))
        self._title_entry = ctk.CTkEntry(form)
        self._title_entry.pack(fill="x", padx=8, pady=2)
        enable_clipboard_bindings(self._title_entry)

        ctk.CTkLabel(form, text="Описание изменений", text_color=TEXT_PRIMARY).pack(anchor="w", padx=8, pady=(8, 2))
        self._desc_entry = ctk.CTkTextbox(form, height=100, fg_color=BG, corner_radius=CORNER_RADIUS)
        self._desc_entry.pack(fill="x", padx=8, pady=2)
        enable_clipboard_bindings(self._desc_entry)

        row = ctk.CTkFrame(form, fg_color=BG_CARD)
        row.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(row, text="Участок:", text_color=TEXT_SECONDARY).pack(side="left")
        self._workshop_entry = ctk.CTkEntry(row, width=220)
        self._workshop_entry.pack(side="left", padx=8)
        enable_clipboard_bindings(self._workshop_entry)

        row2 = ctk.CTkFrame(form, fg_color=BG_CARD)
        row2.pack(fill="x", padx=8, pady=2)
        ctk.CTkLabel(row2, text="Ссылка на схему:", text_color=TEXT_SECONDARY).pack(side="left")
        self._link_entry = ctk.CTkEntry(row2, width=320)
        self._link_entry.pack(side="left", padx=8)
        enable_clipboard_bindings(self._link_entry)

        file_row = ctk.CTkFrame(form, fg_color=BG_CARD)
        file_row.pack(fill="x", padx=8, pady=4)
        self._attach_label = ctk.CTkLabel(
            file_row, text="Файл не выбран", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._attach_label.pack(side="left")
        ctk.CTkButton(
            file_row, text="Обзор...", fg_color=BG_ELEVATED, hover_color=BG_CARD,
            command=self._pick_scheme_file,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            form, text="Создать правку", fg_color=ACCENT, hover_color=ACCENT_HOVER,
            command=self._create_scheme,
        ).pack(anchor="e", padx=8, pady=(8, 6))

    def _pick_scheme_file(self) -> None:
        self._pick_file(assign_to="scheme")

    def _pick_version_file(self) -> None:
        self._pick_file(assign_to="version")

    def _pick_file(self, assign_to: str) -> None:
        path_str = filedialog.askopenfilename(
            title="Выберите файл схемы",
            filetypes=[("PDF/PNG/JPG", "*.pdf *.png *.jpg *.jpeg *.webp"), ("Все файлы", "*.*")],
        )
        if not path_str:
            return
        path = Path(path_str)
        if not path.exists():
            self._set_status("Файл не найден", ok=False)
            return
        self._set_status("Загрузка файла...")

        def worker() -> None:
            try:
                info = self._api.upload_file(path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            file_id = int(info["id"])
            name = info.get("original_name") or path.name
            self._attached_file_id = file_id
            self._attached_file_name = name
            if assign_to == "scheme":
                self.after(0, lambda: self._attach_label.configure(
                    text=f"Файл: {name} (#{file_id})", text_color=SUCCESS
                ))
            else:
                self.after(0, lambda: self._v_file_label.configure(
                    text=f"Файл: {name} (#{file_id})", text_color=SUCCESS
                ))
            self.after(0, lambda: self._set_status("Файл загружен"))

        threading.Thread(target=worker, daemon=True).start()

    def _create_scheme(self) -> None:
        title = self._title_entry.get().strip()
        if len(title) < 2:
            self._set_status("Введите название", ok=False)
            return
        description = self._desc_entry.get("1.0", "end").strip()
        workshop = self._workshop_entry.get().strip()
        link = self._link_entry.get().strip() or None

        def worker() -> None:
            try:
                self._api.create_scheme(
                    title=title,
                    description=description,
                    workshop=workshop,
                    scheme_link=link,
                    file_id=self._attached_file_id,
                )
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._attached_file_id = None
            self._attached_file_name = ""
            self.after(0, lambda: self._set_status("Правка создана"))
            self.after(0, self._reload)
            self.after(0, self._render_create_form_or_empty)

        threading.Thread(target=worker, daemon=True).start()

    def _change_approval(self, new_status: str) -> None:
        if self._selected is None:
            return
        scheme_id = int(self._selected["id"])

        def worker() -> None:
            try:
                self._api.update_scheme(scheme_id, approval_status=new_status)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Статус согласования обновлён"))
            self.after(0, self._reload)

        threading.Thread(target=worker, daemon=True).start()

    def _submit_version(self) -> None:
        if self._selected is None:
            return
        scheme_id = int(self._selected["id"])
        notes = self._v_notes.get("1.0", "end").strip()
        file_id = self._attached_file_id

        def worker() -> None:
            try:
                self._api.add_scheme_version(scheme_id, file_id=file_id, notes=notes)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self._attached_file_id = None
            self._attached_file_name = ""
            self.after(0, lambda: self._set_status("Новая версия добавлена"))
            self.after(0, lambda: self._open({"id": scheme_id}))

        threading.Thread(target=worker, daemon=True).start()

    def _open_viewer(self, file_id: int) -> None:
        self._set_status("Открытие файла...")

        def worker() -> None:
            try:
                meta = self._api.file_info(file_id)
                data = self._api.download_file_bytes(file_id)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return

            def show() -> None:
                self._show_viewer(meta, data)

            self.after(0, show)

        threading.Thread(target=worker, daemon=True).start()

    def _show_viewer(self, meta: dict, data: bytes) -> None:
        if self._viewer_overlay is not None:
            self._viewer_overlay.destroy()
        scheme_id = int(self._selected["id"]) if self._selected else 0

        def on_submit(text: str, screenshot: Path | None) -> None:
            self._submit_viewer_comment(scheme_id, text, screenshot)

        overlay = PdfViewerFrame(
            self,
            file_bytes=data,
            mime=str(meta.get("mime") or ""),
            on_submit_comment=on_submit,
            on_close=self._close_viewer,
            title=f"Схема #{self._selected['id']}: {meta.get('original_name')}",
        )
        overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        overlay.lift()
        self._viewer_overlay = overlay

    def _close_viewer(self) -> None:
        if self._viewer_overlay is not None:
            self._viewer_overlay.destroy()
            self._viewer_overlay = None

    def _submit_viewer_comment(self, scheme_id: int, text: str, screenshot: Path | None) -> None:
        def worker() -> None:
            try:
                notes = text
                if screenshot and screenshot.exists():
                    info = self._api.upload_file(screenshot)
                    notes = f"{text}\n(скриншот: #{int(info['id'])})"
                self._api.add_scheme_version(scheme_id, file_id=None, notes=notes)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Комментарий как новая запись добавлен"))
            self.after(0, lambda: self._open({"id": scheme_id}))

        threading.Thread(target=worker, daemon=True).start()

    def _download_file(self, file_id: int) -> None:
        save_to = filedialog.asksaveasfilename(
            title="Сохранить файл", initialfile=f"scheme_{file_id}"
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
            title=f"Экспорт правок ({fmt})",
            defaultextension=f".{fmt}",
            initialfile=f"schemes.{fmt}",
            filetypes=[(fmt.upper(), f"*.{fmt}")],
        )
        if not save_to:
            return
        path = Path(save_to)
        self._set_status(f"Формирование {fmt}...")

        def worker() -> None:
            try:
                self._api.export("schemes", fmt, path)
            except ApiError as exc:
                self.after(0, lambda m=str(exc): self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status(f"Экспорт сохранён: {path.name}"))

        threading.Thread(target=worker, daemon=True).start()
