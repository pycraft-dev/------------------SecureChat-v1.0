"""Горячие клавиши Ctrl+A/C/V/X/Shift+Insert для CTkEntry и CTkTextbox.

Работает при **любой раскладке** (RU/EN): проверяем keycode клавиши, а не keysym,
потому что при русской раскладке keysym будет 'ocyrillic'/'efcyrillic' и т.п.
Для macOS добавляется Cmd.
"""
from __future__ import annotations

import sys
import tkinter as tk
from typing import Any

_MAC = sys.platform == "darwin"

_KEYCODE_A = 65
_KEYCODE_C = 67
_KEYCODE_V = 86
_KEYCODE_X = 88
_KEYCODE_INSERT = 45

_STATE_CTRL = 0x0004
_STATE_SHIFT = 0x0001
_STATE_CMD = 0x0008


def _is_ctrl_like(event: tk.Event) -> bool:
    """True, если зажат Ctrl (Win/Linux) или Cmd (macOS)."""
    state = getattr(event, "state", 0)
    if _MAC:
        return bool(state & _STATE_CMD)
    return bool(state & _STATE_CTRL)


def _get_inner_widget(widget: Any) -> tk.Widget:
    """Вернуть внутренний tk-виджет (для CTkEntry/CTkTextbox)."""
    inner = getattr(widget, "_entry", None) or getattr(widget, "_textbox", None)
    return inner if inner is not None else widget


def _select_all(event: tk.Event) -> str | None:
    inner = _get_inner_widget(event.widget)
    if isinstance(inner, tk.Entry):
        inner.select_range(0, "end")
        inner.icursor("end")
        return "break"
    if isinstance(inner, tk.Text):
        inner.tag_add("sel", "1.0", "end-1c")
        inner.mark_set("insert", "end-1c")
        return "break"
    return None


def _copy(event: tk.Event) -> str | None:
    inner = _get_inner_widget(event.widget)
    try:
        if isinstance(inner, tk.Entry):
            if inner.selection_present():
                text = inner.selection_get()
            else:
                return "break"
        elif isinstance(inner, tk.Text):
            try:
                text = inner.get("sel.first", "sel.last")
            except tk.TclError:
                return "break"
        else:
            return None
        inner.clipboard_clear()
        inner.clipboard_append(text)
    except tk.TclError:
        pass
    return "break"


def _paste(event: tk.Event) -> str | None:
    inner = _get_inner_widget(event.widget)
    try:
        text = inner.clipboard_get()
    except tk.TclError:
        return "break"
    if isinstance(inner, tk.Entry):
        if inner.selection_present():
            try:
                inner.delete("sel.first", "sel.last")
            except tk.TclError:
                pass
        inner.insert("insert", text)
    elif isinstance(inner, tk.Text):
        try:
            inner.delete("sel.first", "sel.last")
        except tk.TclError:
            pass
        inner.insert("insert", text)
    return "break"


def _cut(event: tk.Event) -> str | None:
    inner = _get_inner_widget(event.widget)
    try:
        if isinstance(inner, tk.Entry):
            if not inner.selection_present():
                return "break"
            text = inner.selection_get()
            inner.clipboard_clear()
            inner.clipboard_append(text)
            inner.delete("sel.first", "sel.last")
        elif isinstance(inner, tk.Text):
            try:
                text = inner.get("sel.first", "sel.last")
            except tk.TclError:
                return "break"
            inner.clipboard_clear()
            inner.clipboard_append(text)
            inner.delete("sel.first", "sel.last")
    except tk.TclError:
        pass
    return "break"


def _on_keypress(event: tk.Event) -> str | None:
    """Единый обработчик Key-события для Ctrl+A/C/V/X (работает при RU/EN раскладке)."""
    if not _is_ctrl_like(event):
        return None
    code = getattr(event, "keycode", 0)
    if code == _KEYCODE_A:
        return _select_all(event)
    if code == _KEYCODE_C:
        return _copy(event)
    if code == _KEYCODE_V:
        return _paste(event)
    if code == _KEYCODE_X:
        return _cut(event)
    return None


def _on_shift_insert(event: tk.Event) -> str | None:
    """Shift+Insert — альтернатива вставке."""
    state = getattr(event, "state", 0)
    if state & _STATE_SHIFT and event.keycode == _KEYCODE_INSERT:
        return _paste(event)
    return None


def enable_clipboard_bindings(widget: Any) -> None:
    """Включить Ctrl+A/C/V/X + Shift+Insert для указанного виджета.

    Подключать к КАЖДОМУ CTkEntry / CTkTextbox сразу после создания.
    Обработчики возвращают 'break' для предотвращения дублирования.
    """
    inner = _get_inner_widget(widget)
    inner.bind("<KeyPress>", _on_keypress, add="+")
    inner.bind("<Shift-KeyPress>", _on_shift_insert, add="+")
    if _MAC:
        inner.bind("<Command-KeyPress>", _on_keypress, add="+")
