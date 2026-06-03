from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from app.db.mssql_client import MssqlClient
from app.services.csv_loader import CsvLoadError, load_csv
from app.services.db_loader import DbLoadError, fetch_prikrep_rows, load_prikrep_rows, replace_prikrep_rows_from_dicts
from app.services.excel_writer import ExcelWriteError, update_flk_excel_from_rows_preserve_extra_sheets, write_flk_excel
from app.services.final_csv_exporter import FinalCsvExportError, export_final_csv
from app.services.flk_result_repository import (
    FlkResultRepositoryError,
    fetch_prikrep_flk_flk_rows,
    fetch_prikrep_flk_rows,
    get_ok_rows,
    replace_prikrep_flk_flk_rows,
    replace_prikrep_flk_rows,
)
from app.services.post_sql_validations import apply_post_sql_validations
from app.services.sql_runner import SqlRunError, run_check_input_data, run_control_flk, run_correct_lpudt_and_move_to_flk
from app.services.validation_params import ProcessingParams
from config.settings_loader import EMPTY_CONNECTION_MESSAGE, load_settings


LOGGER = logging.getLogger(__name__)
ProgressCallback = Callable[[int, str], None]


@dataclass(frozen=True)
class PipelineResult:
    csv_total_rows: int
    csv_empty_rows: int
    csv_non_empty_rows: int
    db_loaded_rows: int | None
    db_skipped_empty_rows: int | None
    first_sql_output_rows_count: int | None
    post_sql_lpu_errors_count: int | None
    post_sql_oid_errors_count: int | None
    post_sql_subdiv_errors_count: int | None
    post_sql_lputype_fixed_count: int | None
    post_sql_deystvie_fixed_count: int | None
    post_sql_ok_rows_count: int | None
    post_sql_error_rows_count: int | None
    post_sql_rows_written_count: int | None
    flk_excel_path: str | None
    ferzl_required_count: int | None
    flk_excel_created: bool
    status_message: str
    stopped_reason: str | None


@dataclass(frozen=True)
class CompletedExcelPipelineResult:
    ok_rows_count: int
    rows_loaded_to_prikrep_count: int
    second_sql_prikrep_rows_count: int
    second_sql_problem_rows_count: int
    control_flk_executed: bool
    control_flk_problem_source_rows_count: int | None
    control_flk_full_rows_count: int | None
    updated_flk_excel_path: str
    updated_flk_excel_rows_count: int
    updated_flk_excel_has_ferzl_sheet: bool
    final_csv_files: list[str]
    final_csv_total_rows: int
    final_csv_children_rows: int
    final_csv_adult_rows: int
    final_csv_single_rows: int
    final_csv_genichesk_split_enabled: bool
    status_message: str


class PipelineError(Exception):
    """Ошибка выполнения текущего сценария ФЛК."""


def run_initial_pipeline(params: ProcessingParams, progress_callback: ProgressCallback | None = None) -> PipelineResult:
    _emit_progress(progress_callback, 1, 10, 10, "Загрузка CSV")
    try:
        csv_result = load_csv(params.csv_path)
    except CsvLoadError as exc:
        LOGGER.exception("Ошибка на этапе: Загрузка CSV")
        raise PipelineError(str(exc)) from exc

    _emit_progress(progress_callback, 2, 10, 20, "Очистка/подготовка рабочих таблиц")
    try:
        settings = load_settings()
    except RuntimeError as exc:
        if str(exc) == EMPTY_CONNECTION_MESSAGE:
            message = (
                "CSV проверен. Настройки БД не заполнены, поэтому загрузка в demo_temp.dbo.input_rows "
                "и выполнение SQL будут доступны на рабочей машине."
            )
            return PipelineResult(
                csv_total_rows=csv_result.total_rows,
                csv_empty_rows=csv_result.empty_rows,
                csv_non_empty_rows=csv_result.non_empty_rows,
                db_loaded_rows=None,
                db_skipped_empty_rows=None,
                first_sql_output_rows_count=None,
                post_sql_lpu_errors_count=None,
                post_sql_oid_errors_count=None,
                post_sql_subdiv_errors_count=None,
                post_sql_lputype_fixed_count=None,
                post_sql_deystvie_fixed_count=None,
                post_sql_ok_rows_count=None,
                post_sql_error_rows_count=None,
                post_sql_rows_written_count=None,
                flk_excel_path=None,
                ferzl_required_count=None,
                flk_excel_created=False,
                status_message=message,
                stopped_reason=EMPTY_CONNECTION_MESSAGE,
            )
        LOGGER.exception("Ошибка на этапе: Очистка/подготовка рабочих таблиц")
        raise PipelineError(str(exc)) from exc

    connection = None
    try:
        client = MssqlClient(settings)
        connection = client.open_connection()
        db_result = load_prikrep_rows(connection, csv_result)
        _emit_progress(progress_callback, 3, 10, 35, "Выполнение первого SQL ФЛК")
        sql_result = run_check_input_data(connection, params.mpi)
        _emit_progress(progress_callback, 4, 10, 50, "Чтение результатов ФЛК")
        flk_rows = fetch_prikrep_flk_rows(connection)
        _emit_progress(progress_callback, 5, 10, 60, "Проверка КОД МО / ОИД / ОИД СП")
        post_sql_result = apply_post_sql_validations(flk_rows, params)
        _emit_progress(progress_callback, 6, 10, 70, "Запись результатов ФЛК")
        post_sql_rows_written_count = replace_prikrep_flk_rows(connection, post_sql_result.rows)
        _emit_progress(progress_callback, 7, 10, 80, "Формирование Excel ФЛК")
        excel_result = write_flk_excel(post_sql_result.rows, params.output_dir)
    except (RuntimeError, DbLoadError, SqlRunError, FlkResultRepositoryError, ExcelWriteError) as exc:
        LOGGER.exception("Ошибка выполнения начального сценария ФЛК")
        raise PipelineError(str(exc)) from exc
    finally:
        if connection is not None:
            connection.close()

    if excel_result.ferzl_required_count > 0:
        _emit_progress(progress_callback, 8, 10, 70, "Требуется ручная проверка ФЕРЗЛ")
        LOGGER.info("Сценарий приостановлен: требуется ручная проверка ФЕРЗЛ")
    else:
        _emit_progress(progress_callback, 8, 10, 80, "Excel ФЛК создан")

    return PipelineResult(
        csv_total_rows=csv_result.total_rows,
        csv_empty_rows=csv_result.empty_rows,
        csv_non_empty_rows=csv_result.non_empty_rows,
        db_loaded_rows=db_result.loaded_rows,
        db_skipped_empty_rows=db_result.skipped_empty_rows,
        first_sql_output_rows_count=sql_result.output_rows_count,
        post_sql_lpu_errors_count=post_sql_result.lpu_errors_count,
        post_sql_oid_errors_count=post_sql_result.oid_errors_count,
        post_sql_subdiv_errors_count=post_sql_result.subdiv_errors_count,
        post_sql_lputype_fixed_count=post_sql_result.lputype_fixed_count,
        post_sql_deystvie_fixed_count=post_sql_result.deystvie_fixed_count,
        post_sql_ok_rows_count=post_sql_result.ok_rows_count,
        post_sql_error_rows_count=post_sql_result.error_rows_count,
        post_sql_rows_written_count=post_sql_rows_written_count,
        flk_excel_path=excel_result.path,
        ferzl_required_count=excel_result.ferzl_required_count,
        flk_excel_created=True,
        status_message=_make_completed_status_message(excel_result.ferzl_required_count),
        stopped_reason="manual_ferzl_required" if excel_result.ferzl_required_count > 0 else None,
    )


def _make_completed_status_message(ferzl_required_count: int) -> str:
    if ferzl_required_count > 0:
        return "Excel-файл ФЛК создан. Требуется ручная проверка ФЕРЗЛ в созданном Excel-файле."
    return "Excel-файл ФЛК создан. Обработка продолжается до финальных CSV."


def continue_after_initial_excel(
    connection,
    excel_path: str,
    output_dir: str,
    genichesk_split_enabled: bool,
    progress_callback: ProgressCallback | None = None,
) -> CompletedExcelPipelineResult:
    try:
        _emit_progress(progress_callback, 8, 10, 80, "Excel ФЛК создан")
        flk_rows = fetch_prikrep_flk_rows(connection)
        replace_prikrep_flk_flk_rows(connection, flk_rows)
    except (RuntimeError, FlkResultRepositoryError) as exc:
        LOGGER.exception("Ошибка подготовки полного ФЛК перед продолжением сценария")
        raise PipelineError(str(exc)) from exc

    return continue_after_completed_excel(
        connection,
        excel_path,
        output_dir,
        genichesk_split_enabled,
        progress_callback=progress_callback,
        emit_excel_read_stage=False,
    )


def continue_after_completed_excel(
    connection,
    excel_path: str,
    output_dir: str,
    genichesk_split_enabled: bool,
    progress_callback: ProgressCallback | None = None,
    emit_excel_read_stage: bool = True,
) -> CompletedExcelPipelineResult:
    try:
        if emit_excel_read_stage:
            _emit_progress(progress_callback, 7, 10, 75, "Чтение заполненного Excel ФЛК")
        flk_rows = fetch_prikrep_flk_rows(connection)
        ok_rows = get_ok_rows(flk_rows)
        _emit_progress(progress_callback, 8, 10, 80, "Загрузка ОК-строк в demo_temp.dbo.input_rows")
        rows_loaded_to_prikrep_count = replace_prikrep_rows_from_dicts(connection, ok_rows)
        _emit_progress(progress_callback, 9, 10, 85, "Выполнение второго SQL ФЛК")
        second_sql_result = run_correct_lpudt_and_move_to_flk(connection)
        problem_rows_count = second_sql_result.output_rows_count
        control_flk_executed = False
        control_flk_problem_source_rows_count = None
        control_flk_full_rows_count = None

        if problem_rows_count > 0:
            _emit_progress(progress_callback, 10, 12, 87, "Выполнение контрольного ФЛК")
            control_sql_result = run_control_flk(connection)
            control_flk_executed = True
            control_flk_problem_source_rows_count = control_sql_result.input_rows_count
            control_flk_full_rows_count = control_sql_result.output_rows_count

        _emit_progress(progress_callback, 11, 12, 88, "Обновление Excel ФЛК")
        full_flk_rows = fetch_prikrep_flk_flk_rows(connection)
        updated_excel_result = update_flk_excel_from_rows_preserve_extra_sheets(excel_path, full_flk_rows)
        _emit_progress(progress_callback, 12, 12, 90, "Формирование итоговых CSV")
        final_rows = fetch_prikrep_rows(connection)
        final_csv_result = export_final_csv(final_rows, output_dir, genichesk_split_enabled)
    except (RuntimeError, DbLoadError, FlkResultRepositoryError, SqlRunError, ExcelWriteError, FinalCsvExportError) as exc:
        LOGGER.exception("Ошибка продолжения сценария после заполненного Excel ФЛК")
        raise PipelineError(str(exc)) from exc

    _emit_progress(progress_callback, 12, 12, 100, "Обработка завершена")

    if control_flk_executed:
        status_message = (
            "Контрольный ФЛК выполнен. Новые ошибки после корректировки LPUDT добавлены в полный ФЛК. "
            "Excel ФЛК обновлен, итоговые CSV сформированы."
        )
    else:
        status_message = "Проблемных строк после корректировки LPUDT нет. Контрольный ФЛК не требуется. Итоговые CSV сформированы."

    return CompletedExcelPipelineResult(
        ok_rows_count=len(ok_rows),
        rows_loaded_to_prikrep_count=rows_loaded_to_prikrep_count,
        second_sql_prikrep_rows_count=second_sql_result.input_rows_count or 0,
        second_sql_problem_rows_count=problem_rows_count,
        control_flk_executed=control_flk_executed,
        control_flk_problem_source_rows_count=control_flk_problem_source_rows_count,
        control_flk_full_rows_count=control_flk_full_rows_count,
        updated_flk_excel_path=updated_excel_result.path,
        updated_flk_excel_rows_count=updated_excel_result.flk_rows_count,
        updated_flk_excel_has_ferzl_sheet=updated_excel_result.has_ferzl_sheet,
        final_csv_files=final_csv_result.files,
        final_csv_total_rows=final_csv_result.total_rows,
        final_csv_children_rows=final_csv_result.children_rows,
        final_csv_adult_rows=final_csv_result.adult_rows,
        final_csv_single_rows=final_csv_result.single_csv_rows,
        final_csv_genichesk_split_enabled=final_csv_result.genichesk_split_enabled,
        status_message=status_message,
    )


def _emit_progress(
    progress_callback: ProgressCallback | None,
    step_number: int,
    total_steps: int,
    percent: int,
    stage: str,
) -> None:
    LOGGER.info("Этап %s/%s: %s", step_number, total_steps, stage)
    if progress_callback is not None:
        progress_callback(percent, stage)


def _self_check() -> None:
    original_fetch = globals()["fetch_prikrep_flk_rows"]
    original_get_ok = globals()["get_ok_rows"]
    original_replace = globals()["replace_prikrep_rows_from_dicts"]
    original_second_sql = globals()["run_correct_lpudt_and_move_to_flk"]
    original_control_sql = globals()["run_control_flk"]
    original_fetch_full = globals()["fetch_prikrep_flk_flk_rows"]
    original_update_excel = globals()["update_flk_excel_from_rows_preserve_extra_sheets"]
    original_fetch_prikrep = globals()["fetch_prikrep_rows"]
    original_export_csv = globals()["export_final_csv"]

    class FakeSqlResult:
        def __init__(self, input_rows_count: int, output_rows_count: int) -> None:
            self.input_rows_count = input_rows_count
            self.output_rows_count = output_rows_count

    class FakeExcelResult:
        def __init__(self, path: str, flk_rows_count: int, has_ferzl_sheet: bool) -> None:
            self.path = path
            self.flk_rows_count = flk_rows_count
            self.has_ferzl_sheet = has_ferzl_sheet

    class FakeCsvResult:
        def __init__(self, files: list[str], total_rows: int, genichesk_split_enabled: bool) -> None:
            self.files = files
            self.total_rows = total_rows
            self.single_csv_rows = total_rows if not genichesk_split_enabled else 0
            self.children_rows = 1 if genichesk_split_enabled else 0
            self.adult_rows = 1 if genichesk_split_enabled else 0
            self.genichesk_split_enabled = genichesk_split_enabled

    control_calls = {"count": 0}
    update_calls = {"count": 0}
    export_calls = {"count": 0}

    try:
        globals()["fetch_prikrep_flk_rows"] = lambda connection: [{"result": "ОК", "enp": "001"}]
        globals()["get_ok_rows"] = lambda rows: rows
        globals()["replace_prikrep_rows_from_dicts"] = lambda connection, rows: len(rows)
        globals()["run_correct_lpudt_and_move_to_flk"] = lambda connection: FakeSqlResult(1, 2)
        globals()["fetch_prikrep_flk_flk_rows"] = lambda connection: [{"result": "Ошибка", "enp": "001"}]

        def fake_update_excel(excel_path, rows):
            update_calls["count"] += 1
            return FakeExcelResult(excel_path, len(rows), True)

        globals()["update_flk_excel_from_rows_preserve_extra_sheets"] = fake_update_excel
        globals()["fetch_prikrep_rows"] = lambda connection: [{"enp": "001"}]

        def fake_export_csv(rows, output_dir, genichesk_split_enabled):
            export_calls["count"] += 1
            return FakeCsvResult([f"{output_dir}/Для_загрузки.csv"], len(rows), genichesk_split_enabled)

        globals()["export_final_csv"] = fake_export_csv

        def fake_control_sql(connection):
            control_calls["count"] += 1
            return FakeSqlResult(2, 5)

        globals()["run_control_flk"] = fake_control_sql
        result = continue_after_completed_excel(object(), "flk.xlsx", "out", False)
        assert result.control_flk_executed is True
        assert result.control_flk_problem_source_rows_count == 2
        assert result.control_flk_full_rows_count == 5
        assert result.updated_flk_excel_path == "flk.xlsx"
        assert result.updated_flk_excel_rows_count == 1
        assert result.final_csv_files == ["out/Для_загрузки.csv"]
        assert result.final_csv_total_rows == 1
        assert control_calls["count"] == 1
        assert update_calls["count"] == 1
        assert export_calls["count"] == 1

        control_calls["count"] = 0
        update_calls["count"] = 0
        export_calls["count"] = 0
        globals()["run_correct_lpudt_and_move_to_flk"] = lambda connection: FakeSqlResult(1, 0)
        result = continue_after_completed_excel(object(), "flk.xlsx", "out", True)
        assert result.control_flk_executed is False
        assert result.control_flk_full_rows_count is None
        assert result.final_csv_genichesk_split_enabled is True
        assert result.final_csv_children_rows == 1
        assert result.final_csv_adult_rows == 1
        assert control_calls["count"] == 0
        assert update_calls["count"] == 1
        assert export_calls["count"] == 1
    finally:
        globals()["fetch_prikrep_flk_rows"] = original_fetch
        globals()["get_ok_rows"] = original_get_ok
        globals()["replace_prikrep_rows_from_dicts"] = original_replace
        globals()["run_correct_lpudt_and_move_to_flk"] = original_second_sql
        globals()["run_control_flk"] = original_control_sql
        globals()["fetch_prikrep_flk_flk_rows"] = original_fetch_full
        globals()["update_flk_excel_from_rows_preserve_extra_sheets"] = original_update_excel
        globals()["fetch_prikrep_rows"] = original_fetch_prikrep
        globals()["export_final_csv"] = original_export_csv


if __name__ == "__main__":
    _self_check()
    print("flk_pipeline self-check ok")
