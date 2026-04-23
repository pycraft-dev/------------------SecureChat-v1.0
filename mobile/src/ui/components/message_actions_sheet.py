"""Контекстные действия сообщения (долгое нажатие)."""
from __future__ import annotations

from typing import Callable

from kivymd.uix.button import MDFlatButton
from kivymd.uix.dialog import MDDialog


class MessageActionsSheet:
    """Диалог с действиями для выбранного сообщения."""

    def __init__(
        self,
        *,
        on_copy: Callable[[], None],
        on_reply: Callable[[], None],
        on_delete: Callable[[], None],
    ) -> None:
        self._on_copy = on_copy
        self._on_reply = on_reply
        self._on_delete = on_delete
        self._dialog: MDDialog | None = None

    def show(self) -> None:
        """Показать диалог действий."""
        self._dialog = MDDialog(
            title="Действия",
            text="Выберите действие для сообщения",
            buttons=[
                MDFlatButton(text="Копировать", on_release=lambda *_: self._run(self._on_copy)),
                MDFlatButton(text="Ответить", on_release=lambda *_: self._run(self._on_reply)),
                MDFlatButton(text="Удалить", on_release=lambda *_: self._run(self._on_delete)),
                MDFlatButton(text="Отмена", on_release=lambda *_: self.dismiss()),
            ],
        )
        self._dialog.open()

    def dismiss(self) -> None:
        """Закрыть диалог."""
        if self._dialog is not None:
            self._dialog.dismiss()
            self._dialog = None

    def _run(self, callback: Callable[[], None]) -> None:
        self.dismiss()
        callback()
