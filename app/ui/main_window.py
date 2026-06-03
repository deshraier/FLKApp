from __future__ import annotations

import logging
import os
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from app.db.mssql_client import MssqlClient
from app.runtime_paths import get_app_root, get_assets_dir, get_logs_dir, get_output_dir
from app.services.excel_reader import ExcelReadError, read_completed_flk_excel
from app.services.flk_pipeline import (
    CompletedExcelPipelineResult,
    PipelineError,
    PipelineResult,
    continue_after_initial_excel,
    continue_after_completed_excel,
    run_initial_pipeline,
)
from app.services.flk_result_repository import (
    FlkResultRepositoryError,
    replace_prikrep_flk_flk_rows,
    replace_prikrep_flk_rows,
)
from app.services.validation_params import ProcessingParams
from app.ui.clipboard_support import install_clipboard_support
from app.ui.log_viewer import LogViewer
from app.version import APP_NAME, APP_VERSION
from config.settings_loader import EMPTY_CONNECTION_MESSAGE, load_settings


LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = get_app_root()
DEFAULT_OUTPUT_DIR = get_output_dir()
FLK_EXCEL_FILENAME = "ФЛК_прикрепления.xlsx"
ATTACHMENT_TYPE_OPTIONS = (
    ("1", "1 — терапевтическое"),
    ("5", "5 — ФАП"),
)
ATTACHMENT_LABEL_TO_CODE = {label: code for code, label in ATTACHMENT_TYPE_OPTIONS}


class MainWindow:
    def __init__(self, root: tk.Tk, log_path: Path | None = None) -> None:
        self.root = root
        self.log_path = log_path
        self.current_params: ProcessingParams | None = None
        self.subdiv_rows: list[tuple[tk.StringVar, tk.StringVar]] = []
        self.is_busy = False
        self.last_progress_stage = "Готово к запуску"

        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1040x820")
        self.root.minsize(920, 720)
        self._set_window_icon()

        self.csv_path_var = tk.StringVar()
        self.output_dir_var = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR))
        self.manual_excel_path_var = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR / FLK_EXCEL_FILENAME))
        self.mpi_var = tk.StringVar()
        self.allowed_lpu_codes_var = tk.StringVar()
        self.allowed_oid_values_var = tk.StringVar()
        self.genichesk_split_var = tk.BooleanVar(value=False)
        self.progress_var = tk.IntVar(value=0)
        self.progress_text_var = tk.StringVar(value="0% — Готово к запуску")

        self._ensure_output_dir(DEFAULT_OUTPUT_DIR)
        self._build_ui()
        install_clipboard_support(self.root)
        self._add_subdiv_row(write_log=False)
        self._append_log(f"{APP_NAME} v{APP_VERSION} готово к вводу параметров.")
        self._append_log(f"Папка для результатов: {self.output_dir_var.get()}")

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self.root, padding=14)
        main_frame.grid(row=0, column=0, sticky="nsew")
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(7, weight=1)

        title = ttk.Label(main_frame, text=f"{APP_NAME} v{APP_VERSION}", font=("Segoe UI", 16, "bold"))
        title.grid(row=0, column=0, sticky="w", pady=(0, 10))

        self._build_csv_group(main_frame).grid(row=1, column=0, sticky="ew", pady=4)
        self._build_db_group(main_frame).grid(row=2, column=0, sticky="ew", pady=4)
        self._build_params_group(main_frame).grid(row=3, column=0, sticky="ew", pady=4)
        self._build_manual_ferzl_group(main_frame).grid(row=4, column=0, sticky="ew", pady=4)
        self._build_actions_group(main_frame).grid(row=5, column=0, sticky="ew", pady=4)
        self._build_progress_group(main_frame).grid(row=6, column=0, sticky="ew", pady=4)
        self._build_log_group(main_frame).grid(row=7, column=0, sticky="nsew", pady=(4, 0))
        ttk.Label(main_frame, text=f"{APP_NAME} v{APP_VERSION}", anchor="e").grid(row=8, column=0, sticky="e", pady=(4, 0))

    def _set_window_icon(self) -> None:
        icon_path = get_assets_dir() / "app_icon.ico"
        if not icon_path.exists():
            return
        try:
            self.root.iconbitmap(str(icon_path))
        except tk.TclError:
            LOGGER.warning("Не удалось установить иконку окна: %s", icon_path)

    def _build_csv_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Шаг 1. Входной CSV и папка результатов", padding=10)
        group.columnconfigure(1, weight=1)

        ttk.Label(group, text="CSV-файл").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(group, textvariable=self.csv_path_var, state="readonly").grid(row=0, column=1, sticky="ew", pady=3)
        ttk.Button(group, text="Выбрать CSV", command=self._choose_csv_file).grid(row=0, column=2, padx=(8, 0), pady=3)

        ttk.Label(group, text="Папка для результатов").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(group, textvariable=self.output_dir_var, state="readonly").grid(row=1, column=1, sticky="ew", pady=3)
        ttk.Button(group, text="Выбрать папку", command=self._choose_output_dir).grid(row=1, column=2, padx=(8, 0), pady=3)
        ttk.Button(group, text="Открыть папку результатов", command=self._open_output_dir).grid(
            row=1, column=3, padx=(8, 0), pady=3
        )
        return group

    def _build_db_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Подключение к БД", padding=10)
        ttk.Button(group, text="Проверить подключение к БД", command=self._on_test_db_clicked).grid(
            row=0, column=0, sticky="w"
        )
        return group

    def _build_params_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Шаг 2. Параметры обработки", padding=10)
        group.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            group,
            text="На выходе надо 2 CSV файла с делением на детей и взрослых (Геническая ЦРБ)",
            variable=self.genichesk_split_var,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        ttk.Label(group, text="MPI").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(group, textvariable=self.mpi_var).grid(row=1, column=1, columnspan=2, sticky="ew", pady=3)

        ttk.Label(group, text="Допустимые КОД МО").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(group, textvariable=self.allowed_lpu_codes_var).grid(row=2, column=1, columnspan=2, sticky="ew", pady=3)

        ttk.Label(group, text="Допустимые ОИД МО").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(group, textvariable=self.allowed_oid_values_var).grid(row=3, column=1, columnspan=2, sticky="ew", pady=3)

        table_header = ttk.Frame(group)
        table_header.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 2))
        table_header.columnconfigure(0, weight=1)
        ttk.Label(table_header, text="Пары ОИД СП и тип прикрепления").grid(row=0, column=0, sticky="w")
        ttk.Button(table_header, text="Добавить ОИД СП", command=self._add_subdiv_row).grid(row=0, column=1, sticky="e")

        self.subdiv_frame = ttk.Frame(group)
        self.subdiv_frame.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.subdiv_frame.columnconfigure(0, weight=1)
        ttk.Label(self.subdiv_frame, text="ОИД СП").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Label(self.subdiv_frame, text="Тип прикрепления").grid(row=0, column=1, sticky="w")
        return group

    def _build_manual_ferzl_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Ручная проверка ФЕРЗЛ", padding=10)
        group.columnconfigure(1, weight=1)

        description = (
            "Если будут строки 'Лицо отсутствует в региональной базе', программа сформирует один Excel-файл ФЛК.\n"
            "Пользователь внесет результаты ручной проверки ФЕРЗЛ в этот же файл,\n"
            "затем загрузит его обратно и продолжит обработку."
        )
        ttk.Label(group, text=description, wraplength=900, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )

        ttk.Label(group, text="Файл ручной проверки ФЛК").grid(row=1, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(group, textvariable=self.manual_excel_path_var, state="readonly").grid(row=1, column=1, sticky="ew")
        self.continue_button = ttk.Button(group, text="Загрузить заполненный Excel ФЛК и продолжить", command=self._on_continue_excel_clicked)
        self.continue_button.grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        return group

    def _build_actions_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Шаг 3. Запуск", padding=10)
        self.run_button = ttk.Button(group, text="Запустить обработку", command=self._on_run_clicked)
        self.run_button.grid(row=0, column=0, sticky="w", ipadx=28, ipady=5)
        ttk.Button(group, text="Показать лог", command=self._show_log_window).grid(row=0, column=1, sticky="w", padx=(10, 0))
        ttk.Button(group, text="Открыть папку логов", command=self._open_logs_dir).grid(row=0, column=2, sticky="w", padx=(10, 0))
        return group

    def _build_progress_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Ход обработки", padding=10)
        group.columnconfigure(0, weight=1)
        ttk.Progressbar(group, variable=self.progress_var, maximum=100, mode="determinate").grid(row=0, column=0, sticky="ew")
        ttk.Label(group, textvariable=self.progress_text_var, anchor="w").grid(row=1, column=0, sticky="ew", pady=(4, 0))
        return group

    def _build_log_group(self, parent: ttk.Frame) -> ttk.LabelFrame:
        group = ttk.LabelFrame(parent, text="Сообщения пользователю", padding=10)
        group.columnconfigure(0, weight=1)
        group.rowconfigure(0, weight=1)

        self.screen_log = tk.Text(group, height=9, wrap="word", state="disabled")
        scrollbar = ttk.Scrollbar(group, orient="vertical", command=self.screen_log.yview)
        self.screen_log.configure(yscrollcommand=scrollbar.set)
        self.screen_log.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        return group

    def _choose_csv_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Выберите CSV-файл",
            filetypes=[("CSV-файлы", "*.csv"), ("Все файлы", "*.*")],
        )
        if file_path:
            self.csv_path_var.set(file_path)
            self._append_log(f"Выбран CSV-файл: {Path(file_path).name}")

    def _choose_output_dir(self) -> None:
        selected_dir = filedialog.askdirectory(
            title="Выберите папку для результатов",
            initialdir=self.output_dir_var.get(),
        )
        if selected_dir:
            output_dir = Path(selected_dir)
            self._ensure_output_dir(output_dir)
            self.output_dir_var.set(str(output_dir))
            self._update_manual_excel_path()
            self._append_log(f"Выбрана папка для результатов: {output_dir}")

    def _open_output_dir(self) -> None:
        try:
            output_dir = self._validated_output_dir()
            os.startfile(str(output_dir))
        except ValueError as error:
            self._show_validation_error(str(error))
        except OSError as error:
            message = f"Не удалось открыть папку результатов: {error}"
            LOGGER.warning(message)
            self._append_log(f"Ошибка: {message}")
            messagebox.showwarning("Папка результатов", message)

    def _add_subdiv_row(self, write_log: bool = True) -> None:
        row_index = len(self.subdiv_rows) + 1
        oid_var = tk.StringVar()
        type_var = tk.StringVar(value=ATTACHMENT_TYPE_OPTIONS[0][1])
        self.subdiv_rows.append((oid_var, type_var))

        ttk.Entry(self.subdiv_frame, textvariable=oid_var).grid(row=row_index, column=0, sticky="ew", padx=(0, 8), pady=2)
        combo = ttk.Combobox(
            self.subdiv_frame,
            textvariable=type_var,
            values=[label for _, label in ATTACHMENT_TYPE_OPTIONS],
            state="readonly",
            width=26,
        )
        combo.grid(row=row_index, column=1, sticky="w", pady=2)
        if write_log:
            self._append_log("Добавлена строка для пары ОИД СП и типа прикрепления.")

    def _on_run_clicked(self) -> None:
        if self.is_busy:
            return

        self._set_progress(5, "Проверка параметров")
        LOGGER.info("Этап 1/10: Проверка параметров")
        try:
            params = self._collect_processing_params()
        except ValueError as error:
            LOGGER.exception("Ошибка на этапе: Проверка параметров")
            self._set_error_progress("Проверка параметров")
            self._show_validation_error(str(error))
            return

        self.current_params = params
        self._set_busy(True)
        threading.Thread(target=self._run_initial_pipeline_worker, args=(params,), daemon=True).start()

    def _on_test_db_clicked(self) -> None:
        try:
            settings = load_settings()
            client = MssqlClient(settings)
            client.test_connection()
        except RuntimeError as error:
            self._show_db_error(str(error))
            return

        LOGGER.info("Подключение к БД успешно проверено.")
        self._append_log("Подключение к БД успешно проверено.")

    def _on_continue_excel_clicked(self) -> None:
        if self.is_busy:
            return

        excel_path = filedialog.askopenfilename(
            title="Выберите заполненный Excel ФЛК",
            initialdir=self.output_dir_var.get(),
            filetypes=[("Excel-файлы", "*.xlsx"), ("Все файлы", "*.*")],
        )
        if not excel_path:
            return

        self._set_busy(True)
        self._set_progress(75, "Чтение заполненного Excel ФЛК")
        threading.Thread(
            target=self._continue_excel_worker,
            args=(excel_path, self.output_dir_var.get().strip() or str(DEFAULT_OUTPUT_DIR), self.genichesk_split_var.get()),
            daemon=True,
        ).start()

    def _run_initial_pipeline_worker(self, params: ProcessingParams) -> None:
        continuation_result = None
        try:
            pipeline_result = run_initial_pipeline(params, progress_callback=self._thread_progress)
        except PipelineError as error:
            LOGGER.exception("Ошибка на этапе: %s", self.last_progress_stage)
            self.root.after(0, self._handle_initial_pipeline_error, str(error), self.last_progress_stage)
            return

        if pipeline_result.stopped_reason is None and pipeline_result.flk_excel_created and pipeline_result.flk_excel_path:
            connection = None
            try:
                settings = load_settings()
                client = MssqlClient(settings)
                connection = client.open_connection()
                continuation_result = continue_after_initial_excel(
                    connection,
                    pipeline_result.flk_excel_path,
                    params.output_dir,
                    params.genichesk_split_enabled,
                    progress_callback=self._thread_progress,
                )
            except RuntimeError as error:
                LOGGER.exception("Ошибка на этапе: %s", self.last_progress_stage)
                self.root.after(0, self._handle_db_error, str(error), self.last_progress_stage)
                return
            except PipelineError as error:
                LOGGER.exception("Ошибка на этапе: %s", self.last_progress_stage)
                self.root.after(0, self._handle_pipeline_error, str(error), self.last_progress_stage)
                return
            finally:
                if connection is not None:
                    connection.close()

        self.root.after(0, self._handle_initial_pipeline_success, params, pipeline_result, continuation_result)

    def _continue_excel_worker(self, excel_path: str, output_dir: str, genichesk_split_enabled: bool) -> None:
        try:
            excel_result = read_completed_flk_excel(excel_path)
        except ExcelReadError as error:
            LOGGER.exception("Ошибка на этапе: Чтение заполненного Excel ФЛК")
            self.root.after(0, self._handle_excel_error, str(error), "Чтение заполненного Excel ФЛК")
            return

        self.root.after(0, self._append_completed_excel_loaded_log, excel_result.flk_rows_count, excel_result.has_ferzl_sheet)

        try:
            settings = load_settings()
        except RuntimeError as error:
            if str(error) == EMPTY_CONNECTION_MESSAGE:
                self.root.after(0, self._handle_empty_db_after_excel)
            else:
                LOGGER.exception("Ошибка на этапе: Загрузка настроек БД")
                self.root.after(0, self._handle_db_error, str(error), "Загрузка настроек БД")
            return

        connection = None
        try:
            self._thread_progress(78, "Запись заполненного Excel ФЛК в БД")
            client = MssqlClient(settings)
            connection = client.open_connection()
            written_count = replace_prikrep_flk_rows(connection, excel_result.rows)
            full_written_count = replace_prikrep_flk_flk_rows(connection, excel_result.rows)
            continuation_result = continue_after_completed_excel(
                connection,
                excel_path,
                output_dir,
                genichesk_split_enabled,
                progress_callback=self._thread_progress,
            )
        except (RuntimeError, FlkResultRepositoryError) as error:
            LOGGER.exception("Ошибка на этапе: %s", self.last_progress_stage)
            self.root.after(0, self._handle_db_error, str(error), self.last_progress_stage)
            return
        except PipelineError as error:
            LOGGER.exception("Ошибка на этапе: %s", self.last_progress_stage)
            self.root.after(0, self._handle_pipeline_error, str(error), self.last_progress_stage)
            return
        finally:
            if connection is not None:
                connection.close()

        self.root.after(0, self._handle_continue_excel_success, written_count, full_written_count, continuation_result)

    def _handle_initial_pipeline_success(
        self,
        params: ProcessingParams,
        pipeline_result: PipelineResult,
        continuation_result: CompletedExcelPipelineResult | None,
    ) -> None:
        self.current_params = params
        LOGGER.info("Параметры обработки успешно собраны.")
        self._append_log("Параметры успешно собраны.")
        self._append_log(self._make_params_summary(params))
        self._append_log(self._make_pipeline_summary(pipeline_result))
        self._append_log("Выходные файлы будут сохранены напрямую в эту папку")
        self._append_log("Если потребуется ручная проверка ФЕРЗЛ, будет использоваться этот Excel-файл.")
        if pipeline_result.stopped_reason == "manual_ferzl_required":
            self._set_progress(70, "Требуется ручная проверка ФЕРЗЛ")
        elif continuation_result is not None:
            self._append_log(self._make_completed_excel_summary(continuation_result))
            self._set_progress(100, "Обработка завершена")
        elif not pipeline_result.stopped_reason and pipeline_result.flk_excel_created:
            self._set_progress(80, "Excel ФЛК создан")
        self._set_busy(False)

    def _handle_initial_pipeline_error(self, message: str, stage: str) -> None:
        self._set_error_progress(stage)
        self._set_busy(False)
        self._show_pipeline_error(message)

    def _handle_continue_excel_success(
        self,
        written_count: int,
        full_written_count: int,
        continuation_result: CompletedExcelPipelineResult,
    ) -> None:
        self._append_log("demo_temp.dbo.flk_result обновлена по заполненному Excel ФЛК.")
        self._append_log(f"Записано строк: {written_count}.")
        self._append_log("Полный ФЛК сохранен в demo_temp.dbo.full_flk_result.")
        self._append_log(f"Записано строк полного ФЛК: {full_written_count}.")
        self._append_log(self._make_completed_excel_summary(continuation_result))
        self._set_progress(100, "Обработка завершена")
        self._set_busy(False)

    def _append_completed_excel_loaded_log(self, flk_rows_count: int, has_ferzl_sheet: bool) -> None:
        ferzl_found = "да" if has_ferzl_sheet else "нет"
        self._append_log("Заполненный Excel ФЛК загружен.")
        self._append_log(f"Строк на листе ФЛК: {flk_rows_count}.")
        self._append_log(f"Лист ФЕРЗЛ найден: {ferzl_found}.")

    def _handle_empty_db_after_excel(self) -> None:
        self._append_log("Настройки БД не заполнены. Продолжение обработки доступно только на рабочей машине.")
        self._set_busy(False)

    def _handle_excel_error(self, message: str, stage: str) -> None:
        self._set_error_progress(stage)
        self._set_busy(False)
        self._show_excel_error(message)

    def _handle_db_error(self, message: str, stage: str) -> None:
        self._set_error_progress(stage)
        self._set_busy(False)
        self._show_db_error(message)

    def _handle_pipeline_error(self, message: str, stage: str) -> None:
        self._set_error_progress(stage)
        self._set_busy(False)
        self._show_pipeline_error(message)

    def _thread_progress(self, percent: int, stage: str) -> None:
        self.last_progress_stage = stage
        self.root.after(0, self._set_progress, percent, stage)

    def _collect_processing_params(self) -> ProcessingParams:
        csv_path = self.csv_path_var.get().strip()
        if not csv_path:
            raise ValueError("Выберите CSV-файл перед запуском обработки.")

        output_dir = self._validated_output_dir()
        mpi = self._read_mpi_input()

        return ProcessingParams(
            csv_path=csv_path,
            output_dir=str(output_dir),
            mpi=mpi,
            allowed_lpu_codes=self._parse_semicolon_values(self.allowed_lpu_codes_var.get()),
            allowed_oid_values=self._parse_semicolon_values(self.allowed_oid_values_var.get()),
            subdiv_type_pairs=self._collect_subdiv_type_pairs(),
            genichesk_split_enabled=self.genichesk_split_var.get(),
        )

    def _read_mpi_input(self) -> int:
        mpi_text = self.mpi_var.get().strip()
        if not mpi_text:
            raise ValueError("Заполните поле MPI.")
        try:
            return int(mpi_text)
        except ValueError as exc:
            raise ValueError("MPI должен быть целым числом.") from exc

    def _validated_output_dir(self) -> Path:
        output_dir_text = self.output_dir_var.get().strip()
        if not output_dir_text:
            raise ValueError("Выберите папку для результатов.")

        output_dir = Path(output_dir_text)
        self._ensure_output_dir(output_dir)
        csv_path = self.csv_path_var.get().strip()
        if csv_path:
            csv_dir = Path(csv_path).parent
            if output_dir.resolve(strict=False) == csv_dir.resolve(strict=False):
                raise ValueError("Папка для результатов не должна совпадать с папкой исходного CSV-файла.")
        return output_dir

    def _update_manual_excel_path(self) -> None:
        output_dir = Path(self.output_dir_var.get().strip() or DEFAULT_OUTPUT_DIR)
        self.manual_excel_path_var.set(str(output_dir / FLK_EXCEL_FILENAME))

    def _ensure_output_dir(self, output_dir: Path) -> None:
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError(f"Не удалось создать папку для результатов: {output_dir}") from exc

    def _collect_subdiv_type_pairs(self) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for display_row, (oid_var, type_var) in enumerate(self.subdiv_rows, start=1):
            subdiv_oid = oid_var.get().strip()
            if not subdiv_oid:
                continue

            attachment_type = ATTACHMENT_LABEL_TO_CODE.get(type_var.get().strip(), "")
            if not attachment_type:
                raise ValueError(f"В строке {display_row} таблицы ОИД СП выберите тип прикрепления.")
            pairs.append((subdiv_oid, attachment_type))
        return pairs

    def _parse_semicolon_values(self, raw_value: str) -> list[str]:
        return [value.strip() for value in raw_value.split(";") if value.strip()]

    def _make_params_summary(self, params: ProcessingParams) -> str:
        csv_name = Path(params.csv_path).name
        split_status = "включено" if params.genichesk_split_enabled else "выключено"
        return (
            "Краткая сводка параметров:\n"
            f"- CSV-файл: {csv_name}\n"
            f"- MPI: {params.mpi}\n"
            f"- Папка для результатов: {params.output_dir}\n"
            f"- Будущий файл ФЛК: {Path(params.output_dir) / FLK_EXCEL_FILENAME}\n"
            f"- Допустимых КОД МО: {len(params.allowed_lpu_codes)}\n"
            f"- Допустимых ОИД МО: {len(params.allowed_oid_values)}\n"
            f"- Пар ОИД СП + тип прикрепления: {len(params.subdiv_type_pairs)}\n"
            f"- Деление на детей и взрослых: {split_status}"
        )

    def _make_pipeline_summary(self, pipeline_result: PipelineResult) -> str:
        lines = [
            "CSV успешно прочитан",
            f"Всего строк данных: {pipeline_result.csv_total_rows}",
            f"Пустых строк: {pipeline_result.csv_empty_rows}",
            f"Непустых строк: {pipeline_result.csv_non_empty_rows}",
        ]

        if pipeline_result.stopped_reason and not pipeline_result.flk_excel_created:
            lines.append(pipeline_result.status_message)

        if pipeline_result.db_loaded_rows is not None:
            lines.extend(
                [
                    "CSV загружен в demo_temp.dbo.input_rows.",
                    f"Загружено строк: {pipeline_result.db_loaded_rows}",
                    f"Пропущено полностью пустых строк: {pipeline_result.db_skipped_empty_rows}",
                ]
            )

        if pipeline_result.first_sql_output_rows_count is not None:
            lines.extend(
                [
                    "Первый SQL-скрипт ФЛК успешно выполнен.",
                    "Результат записан в demo_temp.dbo.flk_result.",
                    f"Строк в demo_temp.dbo.flk_result: {pipeline_result.first_sql_output_rows_count}",
                ]
            )

        if pipeline_result.post_sql_rows_written_count is not None:
            lines.extend(
                [
                    "Python-проверки КОД МО / ОИД / ОИД СП выполнены.",
                    f"Ошибок КОД МО: {pipeline_result.post_sql_lpu_errors_count}",
                    f"Ошибок ОИД МО: {pipeline_result.post_sql_oid_errors_count}",
                    f"Ошибок ОИД СП: {pipeline_result.post_sql_subdiv_errors_count}",
                    f"Исправлено типов прикрепления: {pipeline_result.post_sql_lputype_fixed_count}",
                    f"Исправлено значений действия: {pipeline_result.post_sql_deystvie_fixed_count}",
                    f"Строк ОК: {pipeline_result.post_sql_ok_rows_count}",
                    f"Строк с ошибками: {pipeline_result.post_sql_error_rows_count}",
                ]
            )

        if pipeline_result.flk_excel_created and pipeline_result.flk_excel_path:
            lines.extend(["Excel-файл ФЛК создан:", pipeline_result.flk_excel_path])

        if pipeline_result.ferzl_required_count and pipeline_result.ferzl_required_count > 0:
            lines.extend(
                [
                    "Требуется ручная проверка ФЕРЗЛ.",
                    f"Количество строк для ручной проверки: {pipeline_result.ferzl_required_count}.",
                    "Заполните лист ФЕРЗЛ в этом же Excel-файле.",
                ]
            )
        elif pipeline_result.flk_excel_created:
            lines.append(pipeline_result.status_message)
        return "\n".join(lines)

    def _make_completed_excel_summary(self, result: CompletedExcelPipelineResult) -> str:
        lines = [
            "Второй SQL-скрипт выполнен.",
            f"Строк ОК после ручной проверки: {result.ok_rows_count}.",
            f"Строк загружено в demo_temp.dbo.input_rows перед вторым SQL: {result.rows_loaded_to_prikrep_count}.",
            f"Строк для дальнейшей загрузки в demo_temp.dbo.input_rows: {result.second_sql_prikrep_rows_count}.",
            f"Проблемных строк после корректировки LPUDT: {result.second_sql_problem_rows_count}.",
        ]

        if result.control_flk_executed:
            lines.extend(
                [
                    "Контрольный ФЛК выполнен.",
                    "Новые ошибки после корректировки LPUDT добавлены в полный ФЛК.",
                    "Полный ФЛК обновлен в demo_temp.dbo.full_flk_result.",
                    f"Строк в demo_temp.dbo.full_flk_result: {result.control_flk_full_rows_count}.",
                ]
            )
        else:
            lines.append("Проблемных строк после корректировки LPUDT нет. Контрольный ФЛК не требуется.")

        lines.extend(["Excel-файл ФЛК обновлен:", result.updated_flk_excel_path, "Лист ФЕРЗЛ сохранен без изменений."])

        if result.final_csv_genichesk_split_enabled:
            lines.extend(
                [
                    "Итоговые CSV созданы:",
                    *result.final_csv_files,
                    f"Строк детей: {result.final_csv_children_rows}",
                    f"Строк взрослых: {result.final_csv_adult_rows}",
                ]
            )
        else:
            lines.extend(
                [
                    "Итоговый CSV создан:",
                    result.final_csv_files[0] if result.final_csv_files else "",
                    f"Строк в CSV: {result.final_csv_single_rows}",
                ]
            )
        return "\n".join(lines)

    def _show_validation_error(self, message: str) -> None:
        LOGGER.warning("Ошибка проверки параметров: %s", message)
        self._append_log(f"Ошибка: {message}")
        messagebox.showwarning("Проверьте параметры", message)

    def _show_pipeline_error(self, message: str) -> None:
        LOGGER.warning("Ошибка выполнения сценария: %s", message)
        self._append_log(f"Ошибка выполнения сценария: {message}")
        messagebox.showwarning("Запуск обработки", message)

    def _show_db_error(self, message: str) -> None:
        LOGGER.warning("Ошибка проверки подключения к БД: %s", message)
        self._append_log(f"Ошибка подключения к БД: {message}")
        messagebox.showwarning("Подключение к БД", message)

    def _show_excel_error(self, message: str) -> None:
        LOGGER.warning("Ошибка чтения Excel ФЛК: %s", message)
        self._append_log(f"Ошибка Excel ФЛК: {message}")
        messagebox.showwarning("Заполненный Excel ФЛК", message)

    def _set_busy(self, is_busy: bool) -> None:
        self.is_busy = is_busy
        state = "disabled" if is_busy else "normal"
        self.run_button.configure(state=state)
        self.continue_button.configure(state=state)

    def _set_progress(self, percent: int, stage: str) -> None:
        self.last_progress_stage = stage
        self.progress_var.set(percent)
        self.progress_text_var.set(f"{percent}% — {stage}")

    def _set_error_progress(self, stage: str) -> None:
        current_percent = int(self.progress_var.get())
        self.progress_text_var.set(f"{current_percent}% — Ошибка на этапе: {stage}")

    def _show_log_window(self) -> None:
        LogViewer(self.root, self.log_path)

    def _open_logs_dir(self) -> None:
        logs_dir = get_logs_dir()
        try:
            logs_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(logs_dir))
        except OSError as error:
            message = f"Не удалось открыть папку логов: {error}"
            LOGGER.warning(message)
            self._append_log(f"Ошибка: {message}")
            messagebox.showwarning("Папка логов", message)

    def _append_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.screen_log.configure(state="normal")
        self.screen_log.insert("end", f"[{timestamp}] {message}\n")
        self.screen_log.see("end")
        self.screen_log.configure(state="disabled")
