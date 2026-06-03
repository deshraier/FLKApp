from __future__ import annotations

import tkinter as tk
from tkinter import ttk


_LATIN_AND_CYRILLIC_SHORTCUTS = {
    "a": "<<SelectAll>>",
    "ф": "<<SelectAll>>",
    "c": "<<Copy>>",
    "с": "<<Copy>>",
    "v": "<<Paste>>",
    "м": "<<Paste>>",
    "x": "<<Cut>>",
    "ч": "<<Cut>>",
}

_WINDOWS_KEYCODE_SHORTCUTS = {
    65: "<<SelectAll>>",
    67: "<<Copy>>",
    86: "<<Paste>>",
    88: "<<Cut>>",
}


def install_clipboard_support(root: tk.Misc) -> None:
    menu = _InputContextMenu(root)

    for class_name in ("Entry", "TEntry", "Text", "TCombobox"):
        root.bind_class(class_name, "<Control-KeyPress>", _on_control_key, add="+")
        root.bind_class(class_name, "<Shift-Insert>", _on_shift_insert, add="+")
        root.bind_class(class_name, "<Button-3>", menu.show, add="+")

    root.event_add("<<SelectAll>>", "<Control-a>", "<Control-A>")
    root.bind_class("Entry", "<<SelectAll>>", _select_all, add="+")
    root.bind_class("TEntry", "<<SelectAll>>", _select_all, add="+")
    root.bind_class("Text", "<<SelectAll>>", _select_all, add="+")
    root.bind_class("TCombobox", "<<SelectAll>>", _select_all, add="+")


def _on_control_key(event: tk.Event) -> str | None:
    sequence = _WINDOWS_KEYCODE_SHORTCUTS.get(getattr(event, "keycode", 0))
    if sequence is None:
        sequence = _LATIN_AND_CYRILLIC_SHORTCUTS.get(str(getattr(event, "keysym", "")).lower())

    if sequence is None:
        return None

    widget = event.widget
    if sequence in {"<<Paste>>", "<<Cut>>"} and not _is_editable(widget):
        return "break"

    widget.event_generate(sequence)
    return "break"


def _on_shift_insert(event: tk.Event) -> str:
    if _is_editable(event.widget):
        event.widget.event_generate("<<Paste>>")
    return "break"


def _select_all(event: tk.Event) -> str:
    widget = event.widget
    if isinstance(widget, tk.Text):
        widget.tag_add("sel", "1.0", "end-1c")
        widget.mark_set("insert", "1.0")
        widget.see("insert")
    else:
        try:
            widget.selection_range(0, "end")
            widget.icursor("end")
        except tk.TclError:
            pass
    return "break"


def _is_editable(widget: tk.Widget) -> bool:
    try:
        state = str(widget.cget("state"))
    except tk.TclError:
        return True
    return state not in {"disabled", "readonly"}


class _InputContextMenu:
    def __init__(self, root: tk.Misc) -> None:
        self.menu = tk.Menu(root, tearoff=False)
        self.menu.add_command(label="Вырезать", command=lambda: self._generate("<<Cut>>"))
        self.menu.add_command(label="Копировать", command=lambda: self._generate("<<Copy>>"))
        self.menu.add_command(label="Вставить", command=lambda: self._generate("<<Paste>>"))
        self.menu.add_separator()
        self.menu.add_command(label="Выделить всё", command=lambda: self._generate("<<SelectAll>>"))
        self.widget: tk.Widget | None = None

    def show(self, event: tk.Event) -> str:
        self.widget = event.widget
        try:
            self.widget.focus_set()
        except tk.TclError:
            return "break"

        editable = _is_editable(self.widget)
        self.menu.entryconfigure("Вырезать", state=("normal" if editable else "disabled"))
        self.menu.entryconfigure("Вставить", state=("normal" if editable else "disabled"))
        self.menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _generate(self, sequence: str) -> None:
        if self.widget is None:
            return
        if sequence in {"<<Paste>>", "<<Cut>>"} and not _is_editable(self.widget):
            return
        self.widget.event_generate(sequence)
