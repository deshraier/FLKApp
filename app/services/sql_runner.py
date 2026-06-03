from __future__ import annotations

import re
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.runtime_paths import get_logs_dir, get_sql_dir


CHECK_INPUT_DATA_SCRIPT_ID = "check_input_data"
CORRECT_LPUDT_SCRIPT_ID = "correct_lpudt_and_move_to_flk"
CONTROL_FLK_SCRIPT_ID = "control_flk"
LOGGER = logging.getLogger(__name__)


class SqlRunError(Exception):
    """Ошибка запуска SQL-скрипта ФЛК."""


@dataclass(frozen=True)
class SqlRunResult:
    script_id: str
    affected_or_result_message: str
    output_table: str
    output_rows_count: int
    input_table: str | None = None
    input_rows_count: int | None = None


def run_check_input_data(connection: Any, mpi: int) -> SqlRunResult:
    registry_entry = _load_registry_entry(CHECK_INPUT_DATA_SCRIPT_ID)
    sql_text = _prepare_check_input_sql(_read_sql_script(registry_entry), mpi)
    _write_debug_sql(CHECK_INPUT_DATA_SCRIPT_ID, sql_text)
    output_table = _registry_string(registry_entry, "output_table")

    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(sql_text)
        cursor.execute(f"SELECT COUNT(*) FROM {output_table}")
        row = cursor.fetchone()
        output_rows_count = int(row[0]) if row is not None else 0
        connection.commit()
    except Exception as exc:
        _rollback_quietly(connection)
        safe_message = _sanitize_error_message(str(exc))
        raise SqlRunError(f"Не удалось выполнить первый SQL-скрипт ФЛК: {safe_message}") from exc
    finally:
        if cursor is not None:
            cursor.close()

    return SqlRunResult(
        script_id=CHECK_INPUT_DATA_SCRIPT_ID,
        affected_or_result_message="SQL-скрипт выполнен успешно.",
        output_table=output_table,
        output_rows_count=output_rows_count,
    )


def run_correct_lpudt_and_move_to_flk(connection: Any) -> SqlRunResult:
    registry_entry = _load_registry_entry(CORRECT_LPUDT_SCRIPT_ID)
    sql_text = _read_sql_script(registry_entry)
    input_table = _registry_string(registry_entry, "input_table")
    output_table = _registry_string(registry_entry, "output_table")

    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(sql_text)
        cursor.execute(f"SELECT COUNT(*) FROM {input_table}")
        input_rows_count = _fetch_count(cursor)
        cursor.execute(f"SELECT COUNT(*) FROM {output_table}")
        output_rows_count = _fetch_count(cursor)
        connection.commit()
    except Exception as exc:
        _rollback_quietly(connection)
        safe_message = _sanitize_error_message(str(exc))
        raise SqlRunError(f"Не удалось выполнить второй SQL-скрипт ФЛК: {safe_message}") from exc
    finally:
        if cursor is not None:
            cursor.close()

    return SqlRunResult(
        script_id=CORRECT_LPUDT_SCRIPT_ID,
        affected_or_result_message="Второй SQL-скрипт выполнен успешно.",
        input_table=input_table,
        input_rows_count=input_rows_count,
        output_table=output_table,
        output_rows_count=output_rows_count,
    )


def run_control_flk(connection: Any) -> SqlRunResult:
    registry_entry = _load_registry_entry(CONTROL_FLK_SCRIPT_ID)
    sql_text = _read_sql_script(registry_entry)
    input_tables = _registry_string_list(registry_entry, "input_tables")
    if not input_tables:
        raise SqlRunError("В реестре SQL-скриптов не заполнено поле 'input_tables'.")
    source_table = input_tables[0]
    output_table = _registry_string(registry_entry, "output_table")

    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(sql_text)
        cursor.execute(f"SELECT COUNT(*) FROM {source_table}")
        source_rows_count = _fetch_count(cursor)
        cursor.execute(f"SELECT COUNT(*) FROM {output_table}")
        output_rows_count = _fetch_count(cursor)
        connection.commit()
    except Exception as exc:
        _rollback_quietly(connection)
        safe_message = _sanitize_error_message(str(exc))
        raise SqlRunError(f"Не удалось выполнить контрольный ФЛК: {safe_message}") from exc
    finally:
        if cursor is not None:
            cursor.close()

    return SqlRunResult(
        script_id=CONTROL_FLK_SCRIPT_ID,
        affected_or_result_message="Контрольный ФЛК выполнен успешно.",
        input_table=source_table,
        input_rows_count=source_rows_count,
        output_table=output_table,
        output_rows_count=output_rows_count,
    )


def _load_registry_entry(script_id: str) -> dict[str, Any]:
    registry_path = _registry_path()
    try:
        with registry_path.open("r", encoding="utf-8") as registry_file:
            registry = yaml.safe_load(registry_file)
    except yaml.YAMLError as exc:
        raise SqlRunError(f"Реестр SQL-скриптов поврежден: {registry_path}") from exc
    except OSError as exc:
        raise SqlRunError(f"Не удалось прочитать реестр SQL-скриптов: {registry_path}") from exc

    if not isinstance(registry, dict) or script_id not in registry:
        raise SqlRunError(f"В реестре SQL-скриптов не найдена запись: {script_id}")

    entry = registry[script_id]
    if not isinstance(entry, dict):
        raise SqlRunError(f"Некорректная запись SQL-скрипта в реестре: {script_id}")

    return entry


def _read_sql_script(registry_entry: dict[str, Any]) -> str:
    script_relative_path = _registry_string(registry_entry, "file")
    script_path = get_sql_dir() / script_relative_path
    try:
        sql_text = script_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SqlRunError(f"Не удалось прочитать SQL-скрипт: {script_path}") from exc

    if not sql_text.strip():
        raise SqlRunError(f"SQL-скрипт пустой: {script_path}")

    return sql_text


def _prepare_check_input_sql(sql_text: str, mpi: int) -> str:
    mpi_value = int(mpi)
    prepared_sql, replacements_count = re.subn(
        r"(?m)^(?P<prefix>\s*SET\s+@MPI\s*=\s*)\?(?P<suffix>\s*;)",
        rf"\g<prefix>{mpi_value}\g<suffix>",
        sql_text,
        count=1,
    )
    if replacements_count != 1:
        raise SqlRunError("В первом SQL-скрипте не найдена строка параметра 'SET @MPI = ?;'.")
    return prepared_sql


def _write_debug_sql(script_id: str, sql_text: str) -> None:
    if script_id != CHECK_INPUT_DATA_SCRIPT_ID:
        return

    debug_path = get_logs_dir() / "debug_demo_sql.sql"
    try:
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        debug_path.write_text(sql_text, encoding="utf-8")
        LOGGER.info("Сохранен debug SQL первого ФЛК-скрипта: %s", debug_path)
    except OSError as exc:
        LOGGER.warning("Не удалось сохранить debug SQL первого ФЛК-скрипта: %s", exc)


def _registry_path() -> Path:
    return get_sql_dir() / "registry.yaml"


def _registry_string(registry_entry: dict[str, Any], key: str) -> str:
    value = registry_entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SqlRunError(f"В реестре SQL-скриптов не заполнено поле '{key}'.")
    return value.strip()


def _registry_string_list(registry_entry: dict[str, Any], key: str) -> list[str]:
    value = registry_entry.get(key)
    if not isinstance(value, list):
        raise SqlRunError(f"В реестре SQL-скриптов поле '{key}' должно быть списком.")

    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise SqlRunError(f"В реестре SQL-скриптов поле '{key}' содержит пустое значение.")
        result.append(item.strip())
    return result


def _fetch_count(cursor: Any) -> int:
    row = cursor.fetchone()
    return int(row[0]) if row is not None else 0


def _rollback_quietly(connection: Any) -> None:
    try:
        connection.rollback()
    except Exception:
        pass


def _sanitize_error_message(message: str) -> str:
    sanitized = re.sub(r"PWD\s*=\s*[^;]*", "PWD=***", message, flags=re.IGNORECASE)
    return re.sub(r"Password\s*=\s*[^;]*", "Password=***", sanitized, flags=re.IGNORECASE)


def _self_check() -> None:
    class FakeCursor:
        def __init__(self) -> None:
            self.calls: list[tuple[str, tuple[Any, ...]]] = []
            self.closed = False
            self.counts = [12, 3]

        def execute(self, sql: str, *params: Any) -> "FakeCursor":
            self.calls.append((sql, params))
            return self

        def fetchone(self) -> tuple[int]:
            return (self.counts.pop(0),)

        def close(self) -> None:
            self.closed = True

    class FakeConnection:
        def __init__(self) -> None:
            self.cursor_obj = FakeCursor()
            self.committed = False
            self.rolled_back = False

        def cursor(self) -> FakeCursor:
            return self.cursor_obj

        def commit(self) -> None:
            self.committed = True

        def rollback(self) -> None:
            self.rolled_back = True

    connection = FakeConnection()
    result = run_correct_lpudt_and_move_to_flk(connection)
    first_sql, first_params = connection.cursor_obj.calls[0]
    assert "Корректировка" in _registry_string(_load_registry_entry(CORRECT_LPUDT_SCRIPT_ID), "file")
    assert first_sql.strip()
    assert first_params == ()
    assert result.input_rows_count == 12
    assert result.output_rows_count == 3
    assert connection.committed
    assert not connection.rolled_back
    assert connection.cursor_obj.closed

    control_connection = FakeConnection()
    control_connection.cursor_obj.counts = [3, 15]
    control_result = run_control_flk(control_connection)
    control_sql, control_params = control_connection.cursor_obj.calls[0]
    assert "Контрольный ФЛК.sql" in _registry_string(_load_registry_entry(CONTROL_FLK_SCRIPT_ID), "file")
    assert control_sql.strip()
    assert control_params == ()
    assert control_result.input_rows_count == 3
    assert control_result.output_rows_count == 15
    assert control_connection.committed
    assert not control_connection.rolled_back
    assert control_connection.cursor_obj.closed


if __name__ == "__main__":
    _self_check()
    print("sql_runner self-check ok")
