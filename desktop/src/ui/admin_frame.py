"""Админ-панель desktop-клиента: пользователи и сброс пароля."""
from __future__ import annotations

import threading
from typing import Any, Callable

import customtkinter as ctk

from src.core.api_client import ApiClient, ApiError
from src.ui.clipboard_bindings import enable_clipboard_bindings
from src.ui.theme import (
    ACCENT,
    ACCENT_HOVER,
    BG,
    BG_CARD,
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

# Человекочитаемые названия ролей (в UI показываем русские подписи,
# на бэкенд отправляем исходные значения admin/worker/constructor/...).
ROLE_LABELS: dict[str, str] = {
    "admin": "Администратор",
    "worker": "Рабочий",
    "constructor": "Конструктор",
    "manager": "Менеджер",
    "user": "Пользователь",
}
ROLE_VALUES_BY_LABEL: dict[str, str] = {v: k for k, v in ROLE_LABELS.items()}
ROLE_ORDER: list[str] = ["admin", "worker", "constructor", "manager", "user"]
ROLE_LABELS_ORDERED: list[str] = [ROLE_LABELS[r] for r in ROLE_ORDER]


def _role_to_label(role: str | None) -> str:
    """Перевести имя роли на русский (для UI)."""
    if not role:
        return ROLE_LABELS["worker"]
    return ROLE_LABELS.get(role, role)


def _label_to_role(label: str | None) -> str:
    """Обратное преобразование русской подписи в значение роли (для API)."""
    if not label:
        return "worker"
    return ROLE_VALUES_BY_LABEL.get(label, label)


class AdminFrame(ctk.CTkFrame):
    """Экран админ-панели: список пользователей и изменение параметров."""

    def __init__(self, master: Any, api: ApiClient, on_close: Callable[[], None]) -> None:
        super().__init__(master, fg_color=BG, corner_radius=0)
        self._api = api
        self._on_close = on_close
        self._users: list[dict] = []
        self._selected_user: dict | None = None
        self._build_ui()
        self.after(100, self._reload_users)
        self.after(140, self._reload_release_info)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        root_scroll = ctk.CTkScrollableFrame(self, fg_color=BG)
        root_scroll.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        root_scroll.grid_columnconfigure(0, weight=0, minsize=320)
        root_scroll.grid_columnconfigure(1, weight=1)
        root_scroll.grid_rowconfigure(1, weight=1)

        title = ctk.CTkLabel(
            root_scroll,
            text="Админ-панель",
            font=(FONT_FAMILY, FONT_SIZE_HEADING + 2, "bold"),
            text_color=TEXT_PRIMARY,
        )
        title.grid(row=0, column=0, columnspan=2, sticky="w", padx=20, pady=(16, 10))

        left = ctk.CTkFrame(root_scroll, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        left.grid(row=1, column=0, sticky="nsew", padx=(20, 8), pady=(0, 12))
        left.grid_rowconfigure(2, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left, text="Пользователи", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))

        self._search = ctk.CTkEntry(left, placeholder_text="Поиск", height=34)
        self._search.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        enable_clipboard_bindings(self._search)
        self._search.bind("<KeyRelease>", lambda _e: self._render_users())

        self._users_scroll = ctk.CTkScrollableFrame(left, fg_color=BG_CARD)
        self._users_scroll.grid(row=2, column=0, sticky="nsew", padx=8, pady=(2, 8))

        right = ctk.CTkFrame(root_scroll, fg_color=BG_CARD, corner_radius=CORNER_RADIUS)
        right.grid(row=1, column=1, sticky="nsew", padx=(8, 20), pady=(0, 12))
        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            right, text="Создать пользователя", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))

        self._new_login = ctk.CTkEntry(right, placeholder_text="Логин")
        self._new_login.grid(row=1, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._new_login)
        self._new_display = ctk.CTkEntry(right, placeholder_text="Отображаемое имя")
        self._new_display.grid(row=2, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._new_display)
        self._new_password = ctk.CTkEntry(right, placeholder_text="Пароль", show="*")
        self._new_password.grid(row=3, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._new_password)
        self._new_role = ctk.CTkOptionMenu(right, values=ROLE_LABELS_ORDERED)
        self._new_role.grid(row=4, column=0, sticky="w", padx=12, pady=(4, 8))
        self._new_role.set(ROLE_LABELS["worker"])
        ctk.CTkButton(
            right, text="Создать", fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self._create_user
        ).grid(row=5, column=0, sticky="w", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            right, text="Выбранный пользователь", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=6, column=0, sticky="w", padx=12, pady=(6, 6))

        self._selected_caption = ctk.CTkLabel(right, text="Не выбран", text_color=TEXT_SECONDARY)
        self._selected_caption.grid(row=7, column=0, sticky="w", padx=12, pady=(0, 4))

        self._selected_display = ctk.CTkEntry(right, placeholder_text="Новое отображаемое имя")
        self._selected_display.grid(row=8, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._selected_display)
        self._selected_password = ctk.CTkEntry(right, placeholder_text="Новый пароль", show="*")
        self._selected_password.grid(row=9, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._selected_password)
        self._selected_role = ctk.CTkOptionMenu(right, values=ROLE_LABELS_ORDERED)
        self._selected_role.grid(row=10, column=0, sticky="w", padx=12, pady=(4, 6))
        self._selected_role.set(ROLE_LABELS["worker"])
        self._selected_active = ctk.CTkCheckBox(right, text="Активен")
        self._selected_active.grid(row=11, column=0, sticky="w", padx=12, pady=(0, 6))
        ctk.CTkButton(
            right, text="Сохранить изменения", fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self._update_user
        ).grid(row=12, column=0, sticky="w", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            right, text="Управление автообновлением", font=(FONT_FAMILY, FONT_SIZE_BODY, "bold"), text_color=TEXT_PRIMARY
        ).grid(row=13, column=0, sticky="w", padx=12, pady=(8, 6))
        self._release_current = ctk.CTkLabel(
            right,
            text="Текущий релиз: не опубликован",
            text_color=TEXT_SECONDARY,
            wraplength=540,
            justify="left",
        )
        self._release_current.grid(row=14, column=0, sticky="w", padx=12, pady=(0, 4))
        self._release_version = ctk.CTkEntry(right, placeholder_text="Версия (например, 1.2.0)")
        self._release_version.grid(row=15, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._release_version)
        self._release_url = ctk.CTkEntry(right, placeholder_text="HTTPS-ссылка на новый SecureChat.exe")
        self._release_url.grid(row=16, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._release_url)
        self._release_sha256 = ctk.CTkEntry(right, placeholder_text="SHA256 Windows EXE (64 hex)")
        self._release_sha256.grid(row=17, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._release_sha256)
        self._android_release_url = ctk.CTkEntry(right, placeholder_text="(Опц.) HTTPS-ссылка на Android APK")
        self._android_release_url.grid(row=18, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._android_release_url)
        self._android_release_sha256 = ctk.CTkEntry(right, placeholder_text="(Опц.) SHA256 Android APK")
        self._android_release_sha256.grid(row=19, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._android_release_sha256)
        self._release_notes = ctk.CTkTextbox(right, height=80, fg_color=BG, corner_radius=CORNER_RADIUS)
        self._release_notes.grid(row=20, column=0, sticky="ew", padx=12, pady=4)
        enable_clipboard_bindings(self._release_notes)
        self._release_mandatory = ctk.CTkCheckBox(right, text="Обязательное автообновление для всех")
        self._release_mandatory.grid(row=21, column=0, sticky="w", padx=12, pady=(0, 6))
        self._release_mandatory.select()
        ctk.CTkButton(
            right,
            text="Опубликовать релиз",
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._publish_release,
        ).grid(row=22, column=0, sticky="w", padx=12, pady=(0, 8))

        bottom = ctk.CTkFrame(root_scroll, fg_color=BG)
        bottom.grid(row=2, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 12))
        ctk.CTkButton(
            bottom, text="Назад в чат", fg_color=BG_CARD, hover_color="#3a3a3a", command=self._on_close
        ).pack(side="left")
        ctk.CTkButton(
            bottom, text="Обновить", fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self._reload_users
        ).pack(side="right")

        self._status = ctk.CTkLabel(
            root_scroll,
            text="",
            text_color=TEXT_SECONDARY,
            font=(FONT_FAMILY, FONT_SIZE_SMALL),
        )
        self._status.grid(row=3, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 8))

    def _set_status(self, text: str, ok: bool = True) -> None:
        self._status.configure(text=text, text_color=SUCCESS if ok else DANGER)

    def _reload_users(self) -> None:
        def worker() -> None:
            try:
                users = self._api.list_users()
            except ApiError as exc:
                err = str(exc)
                self.after(0, lambda m=err: self._set_status(m, ok=False))
                return
            self._users = users
            self.after(0, self._render_users)
            self.after(0, lambda: self._set_status("Список пользователей обновлен"))

        threading.Thread(target=worker, daemon=True).start()

    def _reload_release_info(self) -> None:
        def worker() -> None:
            try:
                release = self._api.admin_get_current_desktop_release()
            except ApiError as exc:
                err = str(exc)
                self.after(0, lambda m=err: self._set_status(m, ok=False))
                return

            def apply() -> None:
                if not release:
                    self._release_current.configure(text="Текущий релиз: не опубликован")
                    return
                version = str(release.get("version") or "—")
                mandatory = "да" if bool(release.get("is_mandatory")) else "нет"
                has_android = bool(str(release.get("android_download_url") or "").strip())
                android_text = "есть" if has_android else "нет"
                self._release_current.configure(
                    text=f"Текущий релиз: v{version} (обязательный: {mandatory}, android: {android_text})"
                )

            self.after(0, apply)

        threading.Thread(target=worker, daemon=True).start()

    def _render_users(self) -> None:
        for child in self._users_scroll.winfo_children():
            child.destroy()
        query = self._search.get().strip().lower()
        for user in self._users:
            label = (
                f"{user['id']}: {user.get('display_name') or user.get('login')} "
                f"({_role_to_label(user.get('role'))})"
            )
            if query and query not in label.lower() and query not in user.get("login", "").lower():
                continue
            btn = ctk.CTkButton(
                self._users_scroll,
                text=label,
                anchor="w",
                fg_color="transparent",
                hover_color=BG,
                command=lambda u=user: self._select_user(u),
            )
            btn.pack(fill="x", padx=4, pady=2)

    def _select_user(self, user: dict) -> None:
        self._selected_user = user
        self._selected_caption.configure(text=f"{user.get('login')} (id={user.get('id')})")
        self._selected_display.delete(0, "end")
        self._selected_display.insert(0, user.get("display_name") or "")
        self._selected_password.delete(0, "end")
        self._selected_role.set(_role_to_label(user.get("role") or "worker"))
        self._selected_active.select() if user.get("is_active") else self._selected_active.deselect()

    def _create_user(self) -> None:
        login = self._new_login.get().strip()
        display = self._new_display.get().strip()
        password = self._new_password.get()
        role = _label_to_role(self._new_role.get())
        if not login or not password:
            self._set_status("Введите логин и пароль", ok=False)
            return
        if len(login) < 2:
            self._set_status("Логин должен быть минимум 2 символа", ok=False)
            return
        if len(password) < 8:
            self._set_status("Пароль должен быть минимум 8 символов", ok=False)
            return

        def worker() -> None:
            try:
                self._api.admin_create_user(
                    login=login,
                    password=password,
                    display_name=display or login,
                    role=role,
                )
            except ApiError as exc:
                err = str(exc)
                self.after(0, lambda m=err: self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Пользователь создан"))
            self.after(0, self._reload_users)

        threading.Thread(target=worker, daemon=True).start()

    def _update_user(self) -> None:
        if self._selected_user is None:
            self._set_status("Выбери пользователя слева", ok=False)
            return
        user_id = int(self._selected_user["id"])
        display_name = self._selected_display.get().strip() or None
        password = self._selected_password.get() or None
        role_label = self._selected_role.get() or None
        role = _label_to_role(role_label) if role_label else None
        is_active = bool(self._selected_active.get())
        if password is not None and len(password) < 8:
            self._set_status("Новый пароль должен быть минимум 8 символов", ok=False)
            return

        def worker() -> None:
            try:
                self._api.admin_update_user(
                    user_id,
                    display_name=display_name,
                    password=password,
                    role=role,
                    is_active=is_active,
                )
            except ApiError as exc:
                err = str(exc)
                self.after(0, lambda m=err: self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Изменения сохранены"))
            self.after(0, self._reload_users)

        threading.Thread(target=worker, daemon=True).start()

    def _publish_release(self) -> None:
        version = self._release_version.get().strip()
        download_url = self._release_url.get().strip()
        windows_sha256 = self._release_sha256.get().strip().lower()
        android_download_url = self._android_release_url.get().strip()
        android_sha256 = self._android_release_sha256.get().strip().lower()
        notes = self._release_notes.get("1.0", "end").strip()
        is_mandatory = bool(self._release_mandatory.get())
        if not version:
            self._set_status("Укажите версию релиза", ok=False)
            return
        if not download_url.startswith("https://"):
            self._set_status("Ссылка на EXE должна начинаться с https://", ok=False)
            return
        if len(windows_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in windows_sha256):
            self._set_status("Укажите корректный SHA256 для Windows EXE (64 hex)", ok=False)
            return
        if bool(android_download_url) != bool(android_sha256):
            self._set_status("Для Android укажите и ссылку, и SHA256 (или оставьте пустыми)", ok=False)
            return
        if android_download_url and not android_download_url.startswith("https://"):
            self._set_status("Android-ссылка должна начинаться с https://", ok=False)
            return
        if android_sha256 and (len(android_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in android_sha256)):
            self._set_status("SHA256 Android APK должен содержать 64 hex-символа", ok=False)
            return

        def worker() -> None:
            try:
                self._api.admin_publish_desktop_release(
                    version=version,
                    windows_download_url=download_url,
                    windows_sha256=windows_sha256,
                    android_download_url=android_download_url,
                    android_sha256=android_sha256,
                    notes=notes,
                    is_mandatory=is_mandatory,
                )
            except ApiError as exc:
                err = str(exc)
                self.after(0, lambda m=err: self._set_status(m, ok=False))
                return
            self.after(0, lambda: self._set_status("Релиз опубликован: автообновление включено"))
            self.after(0, self._reload_release_info)

        threading.Thread(target=worker, daemon=True).start()
