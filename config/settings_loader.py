from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.db.connection import MssqlConnectionSettings
from app.runtime_paths import get_config_dir


REQUIRED_KEYS = ("server", "database", "username", "password", "driver")
EMPTY_CONNECTION_MESSAGE = (
    "Настройки подключения к БД не заполнены. Заполните config/settings.local.yaml на рабочей машине."
)


def get_settings_path() -> Path:
    return get_config_dir() / "settings.local.yaml"


def get_settings_example_path() -> Path:
    return get_config_dir() / "settings.example.yaml"


def load_settings(settings_path: str | Path | None = None) -> MssqlConnectionSettings:
    path = Path(settings_path) if settings_path is not None else get_settings_path()
    _ensure_settings_file(path)
    settings = _read_yaml_settings(path)
    missing_keys = [key for key in REQUIRED_KEYS if key not in settings]
    if missing_keys:
        keys_text = ", ".join(missing_keys)
        raise RuntimeError(f"В файле настроек не заполнена структура подключения. Нет ключей: {keys_text}.")

    normalized: dict[str, str] = {}
    for key in REQUIRED_KEYS:
        value = settings[key]
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise RuntimeError(f"В файле настроек параметр '{key}' должен быть строкой.")
        normalized[key] = value.strip()

    if not normalized["server"] or not normalized["username"] or not normalized["password"]:
        raise RuntimeError(EMPTY_CONNECTION_MESSAGE)

    if not normalized["database"] or not normalized["driver"]:
        raise RuntimeError("В файле настроек нужно заполнить параметры database и driver.")

    return MssqlConnectionSettings(
        server=normalized["server"],
        database=normalized["database"],
        username=normalized["username"],
        password=normalized["password"],
        driver=normalized["driver"],
    )


def _read_yaml_settings(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"Файл настроек не найден: {path}")

    try:
        with path.open("r", encoding="utf-8") as settings_file:
            settings = yaml.safe_load(settings_file)
    except yaml.YAMLError as exc:
        raise RuntimeError(f"Файл настроек поврежден или содержит некорректный YAML: {path}") from exc
    except OSError as exc:
        raise RuntimeError(f"Не удалось прочитать файл настроек: {path}") from exc

    if not isinstance(settings, dict):
        raise RuntimeError(f"Файл настроек должен содержать YAML-словарь: {path}")

    return settings


def _ensure_settings_file(path: Path) -> None:
    if path.exists():
        return

    example_path = get_settings_example_path()
    if not example_path.exists():
        return

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Не удалось создать файл настроек из примера: {path}") from exc
