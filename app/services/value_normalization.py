from __future__ import annotations

from typing import Any


def normalize_empty_value(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, str) and value.strip().lower() == "null":
        return ""

    return str(value)
