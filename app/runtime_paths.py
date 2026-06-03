from __future__ import annotations

import sys
from pathlib import Path


def get_app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def get_config_dir() -> Path:
    return get_app_root() / "config"


def get_logs_dir() -> Path:
    return get_app_root() / "logs"


def get_output_dir() -> Path:
    return get_app_root() / "Результат"


def get_sql_dir() -> Path:
    return get_app_root() / "sql"


def get_assets_dir() -> Path:
    return get_app_root() / "assets"
