from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.csv_loader import CsvLoadResult
from app.services.value_normalization import normalize_empty_value


TABLE_NAME = "demo_temp.dbo.input_rows"
BATCH_SIZE = 1000
CSV_TO_DB_COLUMNS = (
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
)


class DbLoadError(Exception):
    """Ошибка загрузки прочитанного CSV в рабочую таблицу БД."""


@dataclass(frozen=True)
class DbLoadResult:
    total_rows: int
    loaded_rows: int
    skipped_empty_rows: int
    batch_size: int


def load_prikrep_rows(
    connection: Any,
    csv_result: CsvLoadResult,
    batch_size: int = BATCH_SIZE,
) -> DbLoadResult:
    if batch_size <= 0:
        raise DbLoadError("Размер пакета загрузки должен быть положительным числом.")

    rows_to_load = []
    for row_index, row in enumerate(csv_result.rows, start=1):
        if _is_empty_row(row):
            continue
        if len(row) != len(CSV_TO_DB_COLUMNS):
            raise DbLoadError(f"Строка {row_index} содержит некорректное количество столбцов для загрузки в БД.")
        rows_to_load.append(tuple(row))
    skipped_empty_rows = csv_result.total_rows - len(rows_to_load)

    cursor = None
    try:
        cursor = connection.cursor()
        _enable_fast_executemany(cursor)
        cursor.execute(f"DELETE FROM {TABLE_NAME};")

        insert_sql = _build_insert_sql()
        for batch in _make_batches(rows_to_load, batch_size):
            cursor.executemany(insert_sql, batch)

        connection.commit()
    except Exception as exc:
        _rollback_quietly(connection)
        raise DbLoadError(f"Не удалось загрузить CSV в таблицу {TABLE_NAME}: {exc}") from exc
    finally:
        if cursor is not None:
            cursor.close()

    return DbLoadResult(
        total_rows=csv_result.total_rows,
        loaded_rows=len(rows_to_load),
        skipped_empty_rows=skipped_empty_rows,
        batch_size=batch_size,
    )


def replace_prikrep_rows_from_dicts(
    connection: Any,
    rows: list[dict[str, Any]],
    batch_size: int = BATCH_SIZE,
) -> int:
    if batch_size <= 0:
        raise DbLoadError("Размер пакета загрузки должен быть положительным числом.")

    rows_to_load = [
        tuple(normalize_empty_value(row.get(column, "")) for column in CSV_TO_DB_COLUMNS)
        for row in rows
    ]

    cursor = None
    try:
        cursor = connection.cursor()
        _enable_fast_executemany(cursor)
        cursor.execute(f"DELETE FROM {TABLE_NAME};")

        insert_sql = _build_insert_sql()
        for batch in _make_batches(rows_to_load, batch_size):
            cursor.executemany(insert_sql, batch)

        connection.commit()
    except Exception as exc:
        _rollback_quietly(connection)
        raise DbLoadError(f"Не удалось загрузить строки в таблицу {TABLE_NAME}: {exc}") from exc
    finally:
        if cursor is not None:
            cursor.close()

    return len(rows_to_load)


def fetch_prikrep_rows(connection: Any) -> list[dict[str, str]]:
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(_build_select_sql())
        return [
            {
                column: normalize_empty_value(row[index])
                for index, column in enumerate(CSV_TO_DB_COLUMNS)
            }
            for row in cursor.fetchall()
        ]
    except Exception as exc:
        raise DbLoadError(f"Не удалось прочитать строки из таблицы {TABLE_NAME}: {exc}") from exc
    finally:
        if cursor is not None:
            cursor.close()


def _build_insert_sql() -> str:
    columns = ", ".join(f"[{column}]" for column in CSV_TO_DB_COLUMNS)
    placeholders = ", ".join("?" for _ in CSV_TO_DB_COLUMNS)
    return f"INSERT INTO {TABLE_NAME} ({columns}) VALUES ({placeholders});"


def _build_select_sql() -> str:
    columns = ", ".join(f"[{column}]" for column in CSV_TO_DB_COLUMNS)
    return f"SELECT {columns} FROM {TABLE_NAME};"


def _make_batches(rows: list[tuple[str, ...]], batch_size: int) -> list[list[tuple[str, ...]]]:
    return [rows[index : index + batch_size] for index in range(0, len(rows), batch_size)]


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


def _is_empty_row(row: list[str]) -> bool:
    return all(value == "" for value in row)


def _self_check() -> None:
    class FakeCursor:
        def __init__(self) -> None:
            self.fast_executemany = False
            self.executed: list[str] = []
            self.batches: list[list[tuple[str, ...]]] = []
            self.closed = False

        def execute(self, sql: str) -> None:
            self.executed.append(sql)

        def fetchall(self) -> list[tuple[Any, ...]]:
            return [
                tuple(
                    None if index == 3 else "NULL" if index == 4 else f"value_{index}"
                    for index in range(len(CSV_TO_DB_COLUMNS))
                )
            ]

        def executemany(self, sql: str, batch: list[tuple[str, ...]]) -> None:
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

    connection = FakeConnection()
    rows = [{column: f"value_{index}" for index, column in enumerate(CSV_TO_DB_COLUMNS)}]
    rows[0]["enp"] = None
    rows[0]["fam"] = "NULL"
    written_count = replace_prikrep_rows_from_dicts(connection, rows, batch_size=1)
    written_row = connection.cursor_obj.batches[0][0]
    assert written_count == 1
    assert len(written_row) == 26
    assert written_row[3] == ""
    assert written_row[4] == ""
    assert connection.cursor_obj.executed[0] == f"DELETE FROM {TABLE_NAME};"
    assert connection.cursor_obj.fast_executemany is True
    assert connection.committed

    fetch_connection = FakeConnection()
    fetched_rows = fetch_prikrep_rows(fetch_connection)
    assert len(fetched_rows) == 1
    assert fetched_rows[0]["enp"] == ""
    assert fetched_rows[0]["fam"] == ""
    assert fetched_rows[0]["deystvie"] == "value_0"
    assert fetch_connection.cursor_obj.executed[0].startswith("SELECT")


if __name__ == "__main__":
    _self_check()
    print("db_loader self-check ok")
