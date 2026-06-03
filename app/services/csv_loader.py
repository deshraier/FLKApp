from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


UTF8_BOM = b"\xef\xbb\xbf"
SUPPORTED_ENCODINGS = ("utf-8-sig", "utf-8", "cp1251")
EXPECTED_HEADERS = [str(number) for number in range(1, 27)]
EXPECTED_COLUMN_COUNT = 26
ENCODING_ERROR_MESSAGE = (
    "Не удалось определить допустимую кодировку CSV. Проверьте файл и сохраните его "
    "в поддерживаемой кодировке."
)
STRUCTURE_ERROR_MESSAGE = (
    "Некорректная структура CSV: ожидаются 26 столбцов с заголовками от 1 до 26."
)


class CsvLoadError(Exception):
    """Ошибка безопасного чтения входного CSV."""


@dataclass(frozen=True)
class CsvLoadResult:
    path: str
    encoding: str
    headers: list[str]
    rows: list[list[str]]
    total_rows: int
    empty_rows: int
    non_empty_rows: int


def load_csv(path: str) -> CsvLoadResult:
    csv_path = Path(path)
    if not csv_path.exists():
        raise CsvLoadError(f"CSV-файл не найден: {csv_path}")

    if not csv_path.is_file():
        raise CsvLoadError(f"Указанный путь не является CSV-файлом: {csv_path}")

    last_csv_error: csv.Error | None = None

    for encoding in _candidate_encodings(csv_path):
        try:
            return _read_csv_with_encoding(csv_path, encoding)
        except UnicodeDecodeError:
            continue
        except csv.Error as error:
            last_csv_error = error
            break

    if last_csv_error is not None:
        raise CsvLoadError(f"Ошибка чтения CSV: {last_csv_error}") from last_csv_error

    raise CsvLoadError(ENCODING_ERROR_MESSAGE)


def _read_csv_with_encoding(csv_path: Path, encoding: str) -> CsvLoadResult:
    rows: list[list[str]] = []
    empty_rows = 0

    try:
        with csv_path.open("r", encoding=encoding, newline="") as csv_file:
            reader = csv.reader(csv_file, delimiter=";", strict=True)
            try:
                headers = next(reader)
            except StopIteration as exc:
                raise CsvLoadError(STRUCTURE_ERROR_MESSAGE) from exc

            if headers != EXPECTED_HEADERS:
                raise CsvLoadError(STRUCTURE_ERROR_MESSAGE)

            for row in reader:
                if len(row) != EXPECTED_COLUMN_COUNT:
                    raise CsvLoadError(
                        f"Некорректное количество столбцов в строке {reader.line_num}: ожидается 26."
                    )

                if _is_empty_row(row):
                    empty_rows += 1

                rows.append(row)
    except OSError as exc:
        raise CsvLoadError(f"Не удалось прочитать CSV-файл: {csv_path}") from exc

    total_rows = len(rows)
    return CsvLoadResult(
        path=str(csv_path),
        encoding=encoding,
        headers=headers,
        rows=rows,
        total_rows=total_rows,
        empty_rows=empty_rows,
        non_empty_rows=total_rows - empty_rows,
    )


def _is_empty_row(row: list[str]) -> bool:
    return all(value == "" for value in row)


def _candidate_encodings(csv_path: Path) -> tuple[str, ...]:
    try:
        has_utf8_bom = csv_path.read_bytes().startswith(UTF8_BOM)
    except OSError as exc:
        raise CsvLoadError(f"Не удалось прочитать CSV-файл: {csv_path}") from exc

    if has_utf8_bom:
        return SUPPORTED_ENCODINGS

    return ("utf-8", "cp1251")
