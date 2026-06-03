from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.services.flk_result_repository import PRIKREP_FLK_FIELDS
from app.services.value_normalization import normalize_empty_value


DEFAULT_FLK_EXCEL_FILENAME = "ФЛК_прикрепления.xlsx"
FLK_SHEET_NAME = "ФЛК"
FERZL_SHEET_NAME = "ФЕРЗЛ"
FERZL_MARKER = "Лицо отсутствует в региональной базе"
FERZL_HEADERS = (
    "ЕНП",
    "Фам",
    "Им",
    "От",
    "Др",
    "",
    "Фам_ФЕРЗЛ",
    "Им_ФЕРЗЛ",
    "От_ФЕРЗЛ",
    "ДР_Ферзл",
)
TEXT_NUMBER_FORMAT = "@"
FLK_EXCEL_HEADERS = tuple(str(index) for index in range(1, len(PRIKREP_FLK_FIELDS) + 1))


@dataclass(frozen=True)
class ExcelWriteResult:
    path: str
    flk_rows_count: int
    ferzl_required_count: int
    has_ferzl_sheet: bool


class ExcelWriteError(Exception):
    """Ошибка формирования Excel-файла ФЛК."""


def write_flk_excel(
    rows: list[dict[str, Any]],
    output_dir: str,
    filename: str = DEFAULT_FLK_EXCEL_FILENAME,
) -> ExcelWriteResult:
    output_path = Path(output_dir)
    try:
        output_path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExcelWriteError(f"Не удалось создать папку результатов: {output_path}") from exc

    excel_path = output_path / filename
    workbook = Workbook()
    flk_sheet = workbook.active
    flk_sheet.title = FLK_SHEET_NAME

    _write_flk_sheet(flk_sheet, rows)

    ferzl_rows = [row for row in rows if FERZL_MARKER in normalize_empty_value(row.get("result", ""))]
    if ferzl_rows:
        ferzl_sheet = workbook.create_sheet(FERZL_SHEET_NAME)
        _write_ferzl_sheet(ferzl_sheet, ferzl_rows)

    try:
        workbook.save(excel_path)
    except OSError as exc:
        raise ExcelWriteError(f"Не удалось сохранить Excel-файл ФЛК: {excel_path}") from exc

    return ExcelWriteResult(
        path=str(excel_path),
        flk_rows_count=len(rows),
        ferzl_required_count=len(ferzl_rows),
        has_ferzl_sheet=bool(ferzl_rows),
    )


def update_flk_excel_from_rows_preserve_extra_sheets(
    excel_path: str,
    rows: list[dict[str, Any]],
) -> ExcelWriteResult:
    path = Path(excel_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExcelWriteError(f"Не удалось создать папку для Excel-файла ФЛК: {path.parent}") from exc

    try:
        workbook = load_workbook(path) if path.exists() else Workbook()
    except OSError as exc:
        raise ExcelWriteError(f"Не удалось открыть Excel-файл ФЛК: {path}") from exc

    flk_sheet = _replace_or_create_flk_sheet(workbook)
    _write_flk_sheet(flk_sheet, rows)

    try:
        workbook.save(path)
    except OSError as exc:
        raise ExcelWriteError(f"Не удалось сохранить Excel-файл ФЛК: {path}") from exc

    ferzl_rows = [row for row in rows if FERZL_MARKER in normalize_empty_value(row.get("result", ""))]
    return ExcelWriteResult(
        path=str(path),
        flk_rows_count=len(rows),
        ferzl_required_count=len(ferzl_rows),
        has_ferzl_sheet=FERZL_SHEET_NAME in workbook.sheetnames,
    )


def _replace_or_create_flk_sheet(workbook: Workbook) -> Worksheet:
    if FLK_SHEET_NAME in workbook.sheetnames:
        sheet_index = workbook.sheetnames.index(FLK_SHEET_NAME)
        workbook.remove(workbook[FLK_SHEET_NAME])
        return workbook.create_sheet(FLK_SHEET_NAME, sheet_index)

    active_sheet = workbook.active
    if (
        len(workbook.sheetnames) == 1
        and active_sheet.max_row == 1
        and active_sheet.max_column == 1
        and active_sheet["A1"].value is None
    ):
        active_sheet.title = FLK_SHEET_NAME
        return active_sheet

    return workbook.create_sheet(FLK_SHEET_NAME, 0)


def _write_flk_sheet(sheet: Worksheet, rows: list[dict[str, Any]]) -> None:
    sheet.append(list(FLK_EXCEL_HEADERS))
    _style_header(sheet)

    for row in rows:
        sheet.append([normalize_empty_value(row.get(field, "")) for field in PRIKREP_FLK_FIELDS])

    _format_sheet(sheet, result_column_name="27")


def _write_ferzl_sheet(sheet: Worksheet, rows: list[dict[str, Any]]) -> None:
    sheet.append(list(FERZL_HEADERS))
    _style_header(sheet)

    for row in rows:
        sheet.append(
            [
                normalize_empty_value(row.get("enp", "")),
                normalize_empty_value(row.get("fam", "")),
                normalize_empty_value(row.get("im", "")),
                normalize_empty_value(row.get("ot", "")),
                normalize_empty_value(row.get("dr", "")),
                "",
                "",
                "",
                "",
                "",
            ]
        )

    _format_sheet(sheet)


def _style_header(sheet: Worksheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True)


def _format_sheet(sheet: Worksheet, result_column_name: str | None = None) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    result_column_index = None
    if result_column_name is not None:
        for cell in sheet[1]:
            if cell.value == result_column_name:
                result_column_index = cell.column
                break

    for row in sheet.iter_rows():
        for cell in row:
            cell.number_format = TEXT_NUMBER_FORMAT
            cell.value = normalize_empty_value(cell.value)
            if result_column_index is not None and cell.column == result_column_index:
                alignment = copy(cell.alignment)
                alignment.wrap_text = True
                cell.alignment = alignment

    for column_cells in sheet.columns:
        column_letter = get_column_letter(column_cells[0].column)
        max_length = max(len(normalize_empty_value(cell.value)) for cell in column_cells)
        width = min(max(max_length + 2, 10), 42)
        if result_column_index is not None and column_cells[0].column == result_column_index:
            width = 55
        sheet.column_dimensions[column_letter].width = width


def _self_check() -> None:
    from tempfile import TemporaryDirectory

    base_row = {field: "" for field in PRIKREP_FLK_FIELDS}
    base_row.update(
        {
            "enp": "0012345678900000",
            "fam": "Иванов",
            "im": "NULL",
            "ot": "Иванович",
            "dr": "20000101",
            "result": FERZL_MARKER,
        }
    )

    with TemporaryDirectory() as tmp:
        result = write_flk_excel([base_row], tmp)
        assert Path(result.path).exists()
        workbook = load_workbook(result.path)
        assert FLK_SHEET_NAME in workbook.sheetnames
        assert FERZL_SHEET_NAME in workbook.sheetnames
        flk_sheet = workbook[FLK_SHEET_NAME]
        assert [cell.value for cell in flk_sheet[1]] == list(FLK_EXCEL_HEADERS)
        assert flk_sheet["F2"].value is None
        assert result.ferzl_required_count == 1
        assert result.has_ferzl_sheet is True

    with TemporaryDirectory() as tmp:
        ok_row = dict(base_row, result="ОК")
        result = write_flk_excel([ok_row], tmp)
        assert Path(result.path).exists()
        workbook = load_workbook(result.path)
        assert FLK_SHEET_NAME in workbook.sheetnames
        assert FERZL_SHEET_NAME not in workbook.sheetnames
        assert result.ferzl_required_count == 0
        assert result.has_ferzl_sheet is False

    with TemporaryDirectory() as tmp:
        excel_path = Path(tmp) / DEFAULT_FLK_EXCEL_FILENAME
        result = write_flk_excel([base_row], tmp)
        workbook = load_workbook(result.path)
        ferzl_sheet = workbook[FERZL_SHEET_NAME]
        ferzl_sheet["G2"] = "ручное значение"
        workbook.save(excel_path)

        updated_row = dict(base_row, fam=None, im="null", result="Ошибка после контрольного ФЛК")
        result = update_flk_excel_from_rows_preserve_extra_sheets(str(excel_path), [updated_row])
        workbook = load_workbook(result.path)
        assert FLK_SHEET_NAME in workbook.sheetnames
        assert FERZL_SHEET_NAME in workbook.sheetnames
        assert workbook[FERZL_SHEET_NAME]["G2"].value == "ручное значение"
        flk_sheet = workbook[FLK_SHEET_NAME]
        assert [cell.value for cell in flk_sheet[1]] == list(FLK_EXCEL_HEADERS)
        assert flk_sheet["E2"].value is None
        assert flk_sheet["F2"].value is None
        assert flk_sheet["AA2"].value == "Ошибка после контрольного ФЛК"

    with TemporaryDirectory() as tmp:
        excel_path = Path(tmp) / DEFAULT_FLK_EXCEL_FILENAME
        result = update_flk_excel_from_rows_preserve_extra_sheets(str(excel_path), [base_row])
        assert Path(result.path).exists()
        workbook = load_workbook(result.path)
        assert FLK_SHEET_NAME in workbook.sheetnames
        assert FERZL_SHEET_NAME not in workbook.sheetnames


if __name__ == "__main__":
    _self_check()
    print("excel_writer self-check ok")
