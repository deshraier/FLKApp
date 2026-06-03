from __future__ import annotations

import logging
import traceback
from typing import Any

from app.runtime_paths import get_logs_dir
from app.services.value_normalization import normalize_empty_value


LOGGER = logging.getLogger(__name__)
PRIKREP_FLK_TABLE = "demo_temp.dbo.flk_result"
PRIKREP_FLK_FULL_TABLE = "demo_temp.dbo.full_flk_result"
PRIKREP_FLK_FIELDS = (
    "deystvie",
    "code_dpfs",
    "ser_num_dpfs",
    "enp",
    "fam",
    "im",
    "ot",
    "dr",
    "mesto_dr",
    "DOCTP",
    "DOCS_DOCN",
    "DOCDT",
    "DOCORG",
    "SS",
    "LPU",
    "LPUAUTO",
    "LPUTYPE",
    "LPUDT",
    "LPUDX",
    "OID",
    "SUBDIV",
    "CODE",
    "SS_DOCTOR",
    "KATEG",
    "SPEC",
    "DT_DOCTOR",
    "result",
)
BATCH_SIZE = 1000


class FlkResultRepositoryError(Exception):
    """Ошибка чтения или записи результата ФЛК в БД."""


def get_ok_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    ok_rows: list[dict[str, str]] = []
    for row in rows:
        result = normalize_empty_value(row.get("result", "")).strip()
        if result not in {"ОК", "OK"}:
            continue

        normalized_row = {
            field: normalize_empty_value(row.get(field, ""))
            for field in PRIKREP_FLK_FIELDS
        }
        normalized_row["result"] = "ОК"
        ok_rows.append(normalized_row)

    return ok_rows


def fetch_prikrep_flk_rows(connection: Any) -> list[dict[str, str]]:
    return _fetch_rows_from_table(connection, PRIKREP_FLK_TABLE)


def fetch_prikrep_flk_flk_rows(connection: Any) -> list[dict[str, str]]:
    return _fetch_rows_from_table(connection, PRIKREP_FLK_FULL_TABLE)


def _fetch_rows_from_table(connection: Any, table_name: str) -> list[dict[str, str]]:
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(_build_select_sql(table_name))
        return [_row_to_dict(row) for row in cursor.fetchall()]
    except Exception as exc:
        raise FlkResultRepositoryError(f"Не удалось прочитать строки из {table_name}: {exc}") from exc
    finally:
        if cursor is not None:
            cursor.close()


def replace_prikrep_flk_rows(
    connection: Any,
    rows: list[dict[str, Any]],
    batch_size: int = BATCH_SIZE,
) -> int:
    return _replace_rows_in_table(connection, PRIKREP_FLK_TABLE, rows, batch_size)


def replace_prikrep_flk_flk_rows(
    connection: Any,
    rows: list[dict[str, Any]],
    batch_size: int = BATCH_SIZE,
) -> int:
    return _replace_rows_in_table(connection, PRIKREP_FLK_FULL_TABLE, rows, batch_size)


def _replace_rows_in_table(
    connection: Any,
    table_name: str,
    rows: list[dict[str, Any]],
    batch_size: int,
) -> int:
    if batch_size <= 0:
        raise FlkResultRepositoryError("Размер пакета записи результата ФЛК должен быть положительным числом.")

    prepared_rows = [_dict_to_tuple(row) for row in rows]
    _validate_prepared_rows(prepared_rows)
    insert_sql = _build_insert_sql(table_name)
    _log_insert_debug(table_name, prepared_rows, insert_sql)

    cursor = None
    try:
        cursor = connection.cursor()
        _enable_fast_executemany(cursor)
        cursor.execute(f"DELETE FROM {table_name};")
        for batch in _make_batches(prepared_rows, batch_size):
            cursor.executemany(insert_sql, batch)
        connection.commit()
    except Exception as exc:
        LOGGER.exception("Не удалось записать строки в %s через executemany.", table_name)
        _rollback_quietly(connection)
        if cursor is not None:
            cursor.close()
            cursor = None
        try:
            _replace_rows_slow_fallback(connection, table_name, prepared_rows, insert_sql, exc)
        except FlkResultRepositoryError:
            raise
        LOGGER.warning("Запись строк в %s выполнена через медленный построчный fallback.", table_name)
    finally:
        if cursor is not None:
            cursor.close()

    return len(prepared_rows)


def _build_select_sql(table_name: str) -> str:
    columns = ", ".join(f"[{field}]" for field in PRIKREP_FLK_FIELDS)
    return f"SELECT {columns} FROM {table_name};"


def _build_insert_sql(table_name: str) -> str:
    columns = ", ".join(f"[{field}]" for field in PRIKREP_FLK_FIELDS)
    placeholders = ", ".join("?" for _ in PRIKREP_FLK_FIELDS)
    return f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders});"


def _row_to_dict(row: Any) -> dict[str, str]:
    return {
        field: _to_text(row[index])
        for index, field in enumerate(PRIKREP_FLK_FIELDS)
    }


def _dict_to_tuple(row: dict[str, Any]) -> tuple[str, ...]:
    return tuple(_to_text(row.get(field, "")) for field in PRIKREP_FLK_FIELDS)


def _to_text(value: Any) -> str:
    return normalize_empty_value(value)


def _make_batches(rows: list[tuple[str, ...]], batch_size: int) -> list[list[tuple[str, ...]]]:
    return [rows[index : index + batch_size] for index in range(0, len(rows), batch_size)]


def _validate_prepared_rows(rows: list[tuple[str, ...]]) -> None:
    expected_columns_count = len(PRIKREP_FLK_FIELDS)
    for row_number, row in enumerate(rows, start=1):
        if len(row) != expected_columns_count:
            raise FlkResultRepositoryError(
                f"Некорректная строка для записи в demo_temp.dbo.flk_result: строка {row_number}, "
                f"ожидалось значений: {expected_columns_count}, получено: {len(row)}."
            )
        if not isinstance(row[-1], str):
            raise FlkResultRepositoryError(
                f"Некорректное значение result для записи в demo_temp.dbo.flk_result: строка {row_number}, "
                f"тип: {type(row[-1]).__name__}."
            )


def _log_insert_debug(table_name: str, rows: list[tuple[str, ...]], insert_sql: str) -> None:
    first_row_values_count = len(rows[0]) if rows else 0
    LOGGER.info(
        "Подготовка записи в %s: строк=%s, колонок=%s, значений в первой строке=%s, placeholders=%s.",
        table_name,
        len(rows),
        len(PRIKREP_FLK_FIELDS),
        first_row_values_count,
        insert_sql.count("?"),
    )
    LOGGER.info("Колонки для записи в %s: %s", table_name, ", ".join(PRIKREP_FLK_FIELDS))
    for index, row in enumerate(rows[:3], start=1):
        LOGGER.info("Строка %s для записи в %s: %s", index, table_name, _short_row(row))


def _replace_rows_slow_fallback(
    connection: Any,
    table_name: str,
    prepared_rows: list[tuple[str, ...]],
    insert_sql: str,
    executemany_error: Exception,
) -> None:
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(f"DELETE FROM {table_name};")
        for row_number, row in enumerate(prepared_rows, start=1):
            try:
                cursor.execute(insert_sql, *row)
            except Exception as row_exc:
                LOGGER.exception("Построчная запись в %s остановилась на строке %s.", table_name, row_number)
                _rollback_quietly(connection)
                _write_insert_error_debug(table_name, row_number, row, executemany_error, row_exc)
                raise FlkResultRepositoryError(
                    f"Не удалось записать строки в {table_name}: {_format_exception_details(row_exc)}"
                ) from row_exc
        connection.commit()
    except FlkResultRepositoryError:
        raise
    except Exception as fallback_exc:
        LOGGER.exception("Медленный fallback записи в %s не выполнен.", table_name)
        _rollback_quietly(connection)
        _write_insert_error_debug(table_name, None, None, executemany_error, fallback_exc)
        raise FlkResultRepositoryError(
            f"Не удалось записать строки в {table_name}: {_format_exception_details(fallback_exc)}"
        ) from fallback_exc
    finally:
        if cursor is not None:
            cursor.close()


def _write_insert_error_debug(
    table_name: str,
    row_number: int | None,
    row: tuple[str, ...] | None,
    executemany_error: Exception,
    fallback_error: Exception,
) -> None:
    debug_path = get_logs_dir() / "debug_demo_insert_error.txt"
    try:
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"table_name: {table_name}",
            f"row_number: {row_number if row_number is not None else ''}",
            f"columns_count: {len(PRIKREP_FLK_FIELDS)}",
            f"columns: {', '.join(PRIKREP_FLK_FIELDS)}",
            f"values_count: {len(row) if row is not None else ''}",
            "values:",
            repr(row),
            "",
            "executemany_error:",
            _format_exception_details(executemany_error),
            "".join(traceback.format_exception(type(executemany_error), executemany_error, executemany_error.__traceback__)),
            "",
            "fallback_error:",
            _format_exception_details(fallback_error),
            "".join(traceback.format_exception(type(fallback_error), fallback_error, fallback_error.__traceback__)),
        ]
        debug_path.write_text("\n".join(lines), encoding="utf-8")
        LOGGER.error("Диагностика ошибки записи %s сохранена в %s.", table_name, debug_path)
    except OSError:
        LOGGER.exception("Не удалось сохранить диагностику ошибки записи %s.", table_name)


def _format_exception_details(exc: Exception) -> str:
    return f"type={type(exc).__name__}; repr={repr(exc)}; str={str(exc)}"


def _short_row(row: tuple[str, ...]) -> str:
    return repr(tuple(_short_value(value) for value in row))


def _short_value(value: str) -> str:
    if len(value) <= 80:
        return value
    return f"{value[:77]}..."


def _enable_fast_executemany(cursor: Any) -> None:
    try:
        cursor.fast_executemany = True
    except (AttributeError, TypeError):
        pass


def _rollback_quietly(connection: Any) -> None:
    try:
        connection.rollback()
    except Exception:
        pass


def _self_check() -> None:
    class FakeCursor:
        def __init__(self) -> None:
            self.fast_executemany = False
            self.executed: list[str] = []
            self.execute_params: list[tuple[str, ...]] = []
            self.batches: list[list[tuple[str, ...]]] = []
            self.closed = False
            self.fail_executemany = False
            self.fail_execute_with_params = False

        def execute(self, sql: str, *params: str) -> None:
            self.executed.append(sql)
            if params:
                self.execute_params.append(params)
                if self.fail_execute_with_params:
                    raise RuntimeError()

        def fetchall(self) -> list[tuple[Any, ...]]:
            return [
                tuple(
                    None if index == 0 else "NULL" if index == 2 else f"value_{index}"
                    for index in range(len(PRIKREP_FLK_FIELDS))
                )
            ]

        def executemany(self, sql: str, batch: list[tuple[str, ...]]) -> None:
            if self.fail_executemany:
                raise RuntimeError()
            self.executed.append(sql)
            self.batches.append(list(batch))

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

    fetch_connection = FakeConnection()
    fetched_rows = fetch_prikrep_flk_rows(fetch_connection)
    assert fetched_rows[0]["deystvie"] == ""
    assert fetched_rows[0]["code_dpfs"] == "value_1"
    assert fetched_rows[0]["ser_num_dpfs"] == ""
    assert fetch_connection.cursor_obj.closed

    replace_connection = FakeConnection()
    rows = [{field: f"value_{index}" for index, field in enumerate(PRIKREP_FLK_FIELDS)}]
    rows[0]["result"] = None
    written_count = replace_prikrep_flk_rows(replace_connection, rows, batch_size=1)
    assert written_count == 1
    assert replace_connection.committed
    assert not replace_connection.rolled_back
    assert replace_connection.cursor_obj.fast_executemany is True
    assert replace_connection.cursor_obj.executed[0] == f"DELETE FROM {PRIKREP_FLK_TABLE};"
    assert len(replace_connection.cursor_obj.batches[0][0]) == 27
    assert replace_connection.cursor_obj.batches[0][0][-1] == ""

    full_fetch_connection = FakeConnection()
    full_fetched_rows = fetch_prikrep_flk_flk_rows(full_fetch_connection)
    assert full_fetched_rows[0]["deystvie"] == ""
    assert f"FROM {PRIKREP_FLK_FULL_TABLE}" in full_fetch_connection.cursor_obj.executed[0]

    full_replace_connection = FakeConnection()
    full_written_count = replace_prikrep_flk_flk_rows(full_replace_connection, rows, batch_size=1)
    assert full_written_count == 1
    assert full_replace_connection.cursor_obj.executed[0] == f"DELETE FROM {PRIKREP_FLK_FULL_TABLE};"
    assert len(full_replace_connection.cursor_obj.batches[0][0]) == 27

    null_connection = FakeConnection()
    rows = [{field: "NULL" for field in PRIKREP_FLK_FIELDS}]
    written_count = replace_prikrep_flk_rows(null_connection, rows, batch_size=1)
    assert written_count == 1
    assert all(value == "" for value in null_connection.cursor_obj.batches[0][0])

    fallback_connection = FakeConnection()
    fallback_connection.cursor_obj.fail_executemany = True
    rows = [{field: f"value_{index}" for index, field in enumerate(PRIKREP_FLK_FIELDS)}]
    fallback_written_count = replace_prikrep_flk_rows(fallback_connection, rows, batch_size=1)
    assert fallback_written_count == 1
    assert fallback_connection.rolled_back
    assert fallback_connection.committed
    assert len(fallback_connection.cursor_obj.execute_params[0]) == 27

    failing_fallback_connection = FakeConnection()
    failing_fallback_connection.cursor_obj.fail_executemany = True
    failing_fallback_connection.cursor_obj.fail_execute_with_params = True
    try:
        replace_prikrep_flk_rows(failing_fallback_connection, rows, batch_size=1)
    except FlkResultRepositoryError as exc:
        assert "type=RuntimeError" in str(exc)
        assert (get_logs_dir() / "debug_demo_insert_error.txt").exists()
    else:
        raise AssertionError("Ожидалась ошибка диагностики построчной записи.")

    ok_rows = get_ok_rows(
        [
            {"result": "OK", "enp": "001"},
            {"result": " ОК ", "enp": "002"},
            {"result": "Ошибка", "enp": "003"},
        ]
    )
    assert len(ok_rows) == 2
    assert all(row["result"] == "ОК" for row in ok_rows)


if __name__ == "__main__":
    _self_check()
    print("flk_result_repository self-check ok")
