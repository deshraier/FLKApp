from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path
from typing import Any

from app.services.db_loader import CSV_TO_DB_COLUMNS
from app.services.value_normalization import normalize_empty_value


SINGLE_CSV_FILENAME = "Для_загрузки.csv"
CHILDREN_CSV_FILENAME = "Для_загрузки_дети.csv"
ADULT_CSV_FILENAME = "Для_загрузки_взрослые.csv"
CSV_HEADERS = tuple(str(index) for index in range(1, len(CSV_TO_DB_COLUMNS) + 1))
CSV_ENCODING = "cp1251"
CSV_DELIMITER = ";"


class FinalCsvExportError(Exception):
    """Ошибка формирования итогового CSV для загрузки."""


@dataclass(frozen=True)
class FinalCsvExportResult:
    files: list[str]
    total_rows: int
    single_csv_rows: int
    children_rows: int
    adult_rows: int
    genichesk_split_enabled: bool


def export_final_csv(
    rows: list[dict[str, Any]],
    output_dir: str,
    genichesk_split_enabled: bool,
) -> FinalCsvExportResult:
    output_path = Path(output_dir)
    try:
        output_path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise FinalCsvExportError(f"Не удалось создать папку для итоговых CSV: {output_path}") from exc

    if not genichesk_split_enabled:
        csv_path = output_path / SINGLE_CSV_FILENAME
        _write_csv(csv_path, rows)
        return FinalCsvExportResult(
            files=[str(csv_path)],
            total_rows=len(rows),
            single_csv_rows=len(rows),
            children_rows=0,
            adult_rows=0,
            genichesk_split_enabled=False,
        )

    children_rows: list[dict[str, Any]] = []
    adult_rows: list[dict[str, Any]] = []
    for row in rows:
        if _is_child_on_attach_date(row):
            children_rows.append(row)
        else:
            adult_rows.append(row)

    children_path = output_path / CHILDREN_CSV_FILENAME
    adult_path = output_path / ADULT_CSV_FILENAME
    _write_csv(children_path, children_rows)
    _write_csv(adult_path, adult_rows)
    return FinalCsvExportResult(
        files=[str(children_path), str(adult_path)],
        total_rows=len(rows),
        single_csv_rows=0,
        children_rows=len(children_rows),
        adult_rows=len(adult_rows),
        genichesk_split_enabled=True,
    )


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    try:
        with path.open("w", encoding=CSV_ENCODING, newline="") as csv_file:
            writer = csv.writer(csv_file, delimiter=CSV_DELIMITER, lineterminator="\r\n")
            writer.writerow(CSV_HEADERS)
            for row in rows:
                writer.writerow([normalize_empty_value(row.get(column, "")) for column in CSV_TO_DB_COLUMNS])
    except OSError as exc:
        raise FinalCsvExportError(f"Не удалось сохранить итоговый CSV: {path}") from exc
    except UnicodeEncodeError as exc:
        raise FinalCsvExportError(f"Не удалось записать итоговый CSV в кодировке {CSV_ENCODING}: {path}") from exc


def _is_child_on_attach_date(row: dict[str, Any]) -> bool:
    birth_date = _parse_yyyymmdd(row.get("dr"))
    attach_date = _parse_yyyymmdd(row.get("LPUDT"))
    if birth_date is None or attach_date is None:
        enp = normalize_empty_value(row.get("enp", ""))
        raise FinalCsvExportError(
            f"Не удалось определить возраст для строки с ЕНП {enp}: некорректная дата рождения или дата прикрепления."
        )

    return add_18_years(birth_date) > attach_date


def _parse_yyyymmdd(value: Any) -> date | None:
    text = normalize_empty_value(value).strip()
    if len(text) != 8 or not text.isdigit():
        return None

    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        return None


def add_18_years(value: date) -> date:
    try:
        return value.replace(year=value.year + 18)
    except ValueError:
        # Техническая обработка редкого случая 29 февраля в невисокосном году.
        return value.replace(year=value.year + 18, day=28)


def _self_check() -> None:
    from tempfile import TemporaryDirectory

    base_row = {column: "" for column in CSV_TO_DB_COLUMNS}
    base_row.update(
        {
            "deystvie": "Р",
            "enp": "0012345678900000",
            "fam": None,
            "im": "NULL",
            "dr": "20100101",
            "LPUDT": "20270101",
            "result": "Этого поля не должно быть в итоговом CSV",
        }
    )

    with TemporaryDirectory() as tmp:
        result = export_final_csv([base_row], tmp, genichesk_split_enabled=False)
        assert result.files == [str(Path(tmp) / SINGLE_CSV_FILENAME)]
        assert result.total_rows == 1
        assert result.single_csv_rows == 1
        with Path(result.files[0]).open("r", encoding=CSV_ENCODING, newline="") as csv_file:
            reader = list(csv.reader(csv_file, delimiter=CSV_DELIMITER))
        assert reader[0] == list(CSV_HEADERS)
        assert len(reader[1]) == 26
        assert "Этого поля" not in CSV_DELIMITER.join(reader[1])
        assert reader[1][4] == ""
        assert reader[1][5] == ""

    child_row = dict(base_row, enp="child", dr="20100102", LPUDT="20280101")
    adult_row = dict(base_row, enp="adult", dr="20100101", LPUDT="20280101")
    with TemporaryDirectory() as tmp:
        result = export_final_csv([child_row, adult_row], tmp, genichesk_split_enabled=True)
        assert len(result.files) == 2
        assert result.children_rows == 1
        assert result.adult_rows == 1
        with Path(result.files[0]).open("r", encoding=CSV_ENCODING, newline="") as csv_file:
            children_reader = list(csv.reader(csv_file, delimiter=CSV_DELIMITER))
        with Path(result.files[1]).open("r", encoding=CSV_ENCODING, newline="") as csv_file:
            adult_reader = list(csv.reader(csv_file, delimiter=CSV_DELIMITER))
        assert children_reader[1][3] == "child"
        assert adult_reader[1][3] == "adult"

    assert add_18_years(date(2008, 2, 29)) == date(2026, 2, 28)


if __name__ == "__main__":
    _self_check()
    print("final_csv_exporter self-check ok")
