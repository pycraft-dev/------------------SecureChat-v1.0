"""Встроенный просмотр PDF/изображений с текстовыми комментариями и скриншотами.

В MVP v2.0 вместо полноценных векторных аннотаций реализован лёгкий просмотр:
- рендер PDF-страниц через PyMuPDF (fitz) — если установлен;
- рендер PNG/JPG/WebP через Pillow;
- кнопка "Комментарий" добавляет текст + опциональный скриншот со странички.

Если PyMuPDF недоступен, пользователь может прикрепить вложение (PDF) как файл.
"""
from __future__ import annotations

import io
import logging
import threading
from pathlib import Path
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image, ImageTk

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

try:
    import fitz  # type: ignore[import-not-found]  # PyMuPDF
    _HAS_FITZ = True
except Exception:  # noqa: BLE001
    _HAS_FITZ = False


class PdfViewerFrame(ctk.CTkFrame):
    """Фрейм просмотра вложения + форма комментария."""

    def __init__(
        self,
        master: Any,
        *,
        file_bytes: bytes | None,
        mime: str,
        on_submit_comment: Callable[[str, Path | None], None],
        on_close: Callable[[], None],
        title: str = "Просмотр",
    ) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._on_submit = on_submit_comment
        self._on_close = on_close
        self._title_text = title
        self._file_bytes = file_bytes
        self._mime = (mime or "").lower()
        self._pages: list[ImageTk.PhotoImage] = []
        self._current_page = 0
        self._screenshot_path: Path | None = None
        self._build_ui()
        self.after(50, self._load_async)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color=BG)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 6))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text=self._title_text,
            font=(FONT_FAMILY, FONT_SIZE_HEADING, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            header,
            text="Закрыть",
            fg_color=BG_CARD,
            hover_color=BG_ELEVATED,
            command=self._on_close,
            width=100,
        ).grid(row=0, column=1, sticky="e")

        body = ctk.CTkFrame(self, fg_color=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=4)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0, minsize=320)
        body.grid_rowconfigure(0, weight=1)

        self._preview_area = ctk.CTkScrollableFrame(body, fg_color=BG_CARD)
        self._preview_area.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        side = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        side.grid(row=0, column=1, sticky="nsew")
        side.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            side,
            text="Комментарий к документу",
            font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=12, pady=(12, 6), sticky="w")

        self._comment = ctk.CTkTextbox(side, height=180, fg_color=BG, corner_radius=CORNER_RADIUS)
        self._comment.grid(row=1, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._comment)

        ctk.CTkButton(
            side,
            text="Прикрепить скриншот",
            fg_color=BG_ELEVATED,
            hover_color=BG,
            command=self._attach_screenshot,
        ).grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 2))

        self._screenshot_label = ctk.CTkLabel(
            side, text="Скриншот не выбран", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._screenshot_label.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 6))

        ctk.CTkButton(
            side,
            text="Отправить комментарий",
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._submit_comment,
        ).grid(row=4, column=0, sticky="ew", padx=12, pady=(4, 10))

        nav = ctk.CTkFrame(self, fg_color=BG)
        nav.grid(row=2, column=0, sticky="ew", padx=16, pady=(2, 10))
        ctk.CTkButton(
            nav, text="◀", width=60, fg_color=BG_CARD, hover_color=BG_ELEVATED, command=self._prev_page
        ).pack(side="left")
        self._page_label = ctk.CTkLabel(
            nav, text="—", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL)
        )
        self._page_label.pack(side="left", padx=12)
        ctk.CTkButton(
            nav, text="▶", width=60, fg_color=BG_CARD, hover_color=BG_ELEVATED, command=self._next_page
        ).pack(side="left")

        self._status = ctk.CTkLabel(self, text="", text_color=TEXT_SECONDARY, font=(FONT_FAMILY, FONT_SIZE_SMALL))
        self._status.grid(row=3, column=0, sticky="w", padx=16, pady=(0, 8))

    def _set_status(self, text: str, ok: bool = True) -> None:
        self._status.configure(text=text, text_color=SUCCESS if ok else DANGER)

    def _load_async(self) -> None:
        if not self._file_bytes:
            self._set_status("Файл не загружен", ok=False)
            return

        def worker() -> None:
            try:
                pages = self._render_pages(self._file_bytes or b"")
            except Exception as exc:  # noqa: BLE001
                _logger.exception("pdf render failed")
                self.after(0, lambda m=str(exc): self._set_status(f"Не удалось открыть: {m}", ok=False))
                return
            self.after(0, lambda: self._apply_pages(pages))

        threading.Thread(target=worker, daemon=True).start()

    def _render_pages(self, data: bytes) -> list[Image.Image]:
        """Вернуть список Pillow-изображений страниц (или одну страницу для PNG/JPG)."""
        if self._mime.startswith("image/"):
            return [Image.open(io.BytesIO(data))]
        if self._mime == "application/pdf":
            if not _HAS_FITZ:
                raise RuntimeError(
                    "Для PDF требуется пакет PyMuPDF (pip install pymupdf). Используйте 'Скачать'."
                )
            images: list[Image.Image] = []
            doc = fitz.open(stream=data, filetype="pdf")
            try:
                for page in doc:
                    pix = page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4))
                    images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            finally:
                doc.close()
            return images
        raise RuntimeError(f"Неподдерживаемый тип: {self._mime}")

    def _apply_pages(self, pages: list[Image.Image]) -> None:
        self._pages = []
        for image in pages:
            preview = image.copy()
            preview.thumbnail((980, 720))
            self._pages.append(ImageTk.PhotoImage(preview))
        self._current_page = 0
        self._render_current()
        self._set_status(f"Загружено страниц: {len(self._pages)}", ok=True)

    def _render_current(self) -> None:
        for child in self._preview_area.winfo_children():
            child.destroy()
        if not self._pages:
            self._page_label.configure(text="—")
            return
        page = self._pages[self._current_page]
        label = ctk.CTkLabel(self._preview_area, text="", image=page)
        label.pack(padx=8, pady=8)
        self._page_label.configure(text=f"Стр. {self._current_page + 1} / {len(self._pages)}")

    def _prev_page(self) -> None:
        if not self._pages:
            return
        self._current_page = (self._current_page - 1) % len(self._pages)
        self._render_current()

    def _next_page(self) -> None:
        if not self._pages:
            return
        self._current_page = (self._current_page + 1) % len(self._pages)
        self._render_current()

    def _attach_screenshot(self) -> None:
        from tkinter import filedialog

        path_str = filedialog.askopenfilename(
            title="Выберите скриншот",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.gif"), ("Все файлы", "*.*")],
        )
        if not path_str:
            return
        path = Path(path_str)
        if not path.exists():
            self._set_status("Файл не найден", ok=False)
            return
        self._screenshot_path = path
        self._screenshot_label.configure(text=f"Выбран: {path.name}", text_color=SUCCESS)

    def _submit_comment(self) -> None:
        text = self._comment.get("1.0", "end").strip()
        if not text:
            self._set_status("Введите текст комментария", ok=False)
            return
        try:
            self._on_submit(text, self._screenshot_path)
        except Exception as exc:  # noqa: BLE001
            self._set_status(str(exc), ok=False)
            return
        self._comment.delete("1.0", "end")
        self._screenshot_path = None
        self._screenshot_label.configure(text="Скриншот не выбран", text_color=TEXT_SECONDARY)
        self._set_status("Комментарий отправлен", ok=True)
