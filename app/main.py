from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
import tkinter as tk

from app.runtime_paths import get_logs_dir
from app.ui.main_window import MainWindow
from app.version import APP_NAME, APP_VERSION


def setup_logging() -> Path:
    logs_dir = get_logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)

    log_path = logs_dir / f"flk_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )
    return log_path


def run_app() -> int:
    log_path = setup_logging()
    logging.getLogger(__name__).info("%s v%s запущено. Файл лога: %s", APP_NAME, APP_VERSION, log_path)

    root = tk.Tk()
    MainWindow(root, log_path=log_path)
    root.mainloop()
    return 0
