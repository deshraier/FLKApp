from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from app.runtime_paths import get_logs_dir


class LogViewer(tk.Toplevel):
    def __init__(self, parent: tk.Misc, log_path: Path | None) -> None:
        super().__init__(parent)
        self.log_path = log_path
        self.title("Текущий лог")
        self.geometry("900x620")
        self.minsize(720, 420)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        path_text = str(log_path) if log_path is not None else "Текущий лог-файл не найден"
        ttk.Label(self, text=path_text, anchor="w").grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))

        self.text = scrolledtext.ScrolledText(self, wrap="word", state="disabled")
        self.text.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)

        buttons = ttk.Frame(self)
        buttons.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 10))
        buttons.columnconfigure(3, weight=1)
        ttk.Button(buttons, text="Обновить", command=self.refresh).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(buttons, text="Открыть папку логов", command=self.open_logs_dir).grid(row=0, column=1, padx=6)
        ttk.Button(buttons, text="Копировать всё", command=self.copy_all).grid(row=0, column=2, padx=6)

        self.refresh()

    def refresh(self) -> None:
        if self.log_path is None or not self.log_path.exists():
            content = "Текущий лог-файл не найден."
        else:
            try:
                content = self.log_path.read_text(encoding="utf-8")
            except OSError as exc:
                content = f"Не удалось прочитать лог-файл: {exc}"

        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")

    def open_logs_dir(self) -> None:
        logs_dir = get_logs_dir()
        try:
            logs_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(logs_dir))
        except OSError as exc:
            messagebox.showwarning("Папка логов", f"Не удалось открыть папку логов: {exc}")

    def copy_all(self) -> None:
        content = self.text.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(content)
