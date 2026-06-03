from __future__ import annotations

from pathlib import Path
from typing import Any

from dataclasses import dataclass
from openpyxl import Workbook, load_workbook

from app.services.excel_writer import FERZL_SHEET_NAME, FLK_EXCEL_HEADERS, FLK_SHEET_NAME
from app.services.flk_result_repository import PRIKREP_FLK_FIELDS
from app.services.value_normalization import normalize_empty_value


STRUCTURE_ERROR_MESSAGE = "Некорректная структура листа 'ФЛК': ожидаются заголовки от 1 до 27."


class ExcelReadError(Exception):
    """Ошибка чтения заполненного Excel-файла ФЛК."""


@dataclass(frozen=True)
class CompletedFlkExcelReadResult:
    rows: list[dict[str, str]]
    flk_rows_count: int
    has_ferzl_sheet: bool


def read_flk_excel(path: str) -> list[dict[str, str]]:
    return read_completed_flk_excel(path).rows


def read_completed_flk_excel(path: str) -> CompletedFlkExcelReadResult:
    excel_path = Path(path)
    if not excel_path.exists():
        raise ExcelReadError(f"Excel-файл ФЛК не найден: {excel_path}")

    try:
        workbook = load_workbook(excel_path, data_only=True)
    except OSError as exc:
        raise ExcelReadError(f"Не удалось прочитать Excel-файл ФЛК: {excel_path}") from exc

    if FLK_SHEET_NAME not in workbook.sheetnames:
        raise ExcelReadError("В Excel-файле не найден лист 'ФЛК'.")

    sheet = workbook[FLK_SHEET_NAME]
    headers = [normalize_empty_value(cell.value) for cell in sheet[1]]
    if headers != list(FLK_EXCEL_HEADERS):
        raise ExcelReadError(STRUCTURE_ERROR_MESSAGE)

    rows: list[dict[str, str]] = []
    for values in sheet.iter_rows(min_row=2, max_col=len(PRIKREP_FLK_FIELDS), values_only=True):
        rows.append(
            {
                field: _normalize_field_value(field, values[index])
                for index, field in enumerate(PRIKREP_FLK_FIELDS)
            }
        )

    return CompletedFlkExcelReadResult(
        rows=rows,
        flk_rows_count=len(rows),
        has_ferzl_sheet=FERZL_SHEET_NAME in workbook.sheetnames,
    )


def _normalize_field_value(field: str, value: Any) -> str:
    normalized = normalize_empty_value(value)
    if field == "result" and normalized in {"OK", "ОК"}:
        return "ОК"
    return normalized


def _self_check() -> None:
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as tmp:
        excel_path = Path(tmp) / "flk.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = FLK_SHEET_NAME
        sheet.append(list(FLK_EXCEL_HEADERS))
        row: list[Any] = ["" for _ in PRIKREP_FLK_FIELDS]
        row[0] = "Р"
        row[3] = "0012345678900000"
        row[4] = None
        row[5] = "null"
        row[6] = "NULL"
        row[26] = "ОК"
        sheet.append(row)
        workbook.save(excel_path)

        workbook.create_sheet(FERZL_SHEET_NAME)
        workbook.save(excel_path)

        result = read_completed_flk_excel(str(excel_path))
        assert result.flk_rows_count == 1
        assert result.has_ferzl_sheet is True
        assert result.rows[0]["deystvie"] == "Р"
        assert result.rows[0]["enp"] == "0012345678900000"
        assert result.rows[0]["fam"] == ""
        assert result.rows[0]["im"] == ""
        assert result.rows[0]["ot"] == ""
        assert result.rows[0]["result"] == "ОК"

    with TemporaryDirectory() as tmp:
        bad_excel_path = Path(tmp) / "bad.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = FLK_SHEET_NAME
        sheet.append(list(PRIKREP_FLK_FIELDS))
        workbook.save(bad_excel_path)

        try:
            read_flk_excel(str(bad_excel_path))
        except ExcelReadError as error:
            assert str(error) == STRUCTURE_ERROR_MESSAGE
        else:
            raise AssertionError("Excel with internal headers was accepted")


if __name__ == "__main__":
    _self_check()
    print("excel_reader self-check ok")
