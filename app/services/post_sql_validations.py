from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from app.services.validation_params import ProcessingParams


CSV_RESULT_FIELDS = (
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

OK_RESULT = "ОК"
OK_ALIASES = {"", "OK", "ОК"}
REGISTRATION_ACTIONS = {"р", "Р", "p", "P"}

LPU_MISSING_ERROR = "Отсутствует КОД МО"
LPU_INVALID_ERROR = "Не верный КОД МО"
OID_MISSING_ERROR = "Отсутствует ОИД"
OID_INVALID_ERROR = "Не верный ОИД"
SUBDIV_INVALID_ERROR = "Не верный ОИД СП"


@dataclass(frozen=True)
class PostSqlValidationResult:
    rows: list[dict[str, str]]
    lpu_errors_count: int
    oid_errors_count: int
    subdiv_errors_count: int
    lputype_fixed_count: int
    deystvie_fixed_count: int
    ok_rows_count: int
    error_rows_count: int


def apply_post_sql_validations(
    rows: list[dict[str, Any]],
    params: ProcessingParams,
) -> PostSqlValidationResult:
    validated_rows = [_normalize_row(row) for row in deepcopy(rows)]

    allowed_lpu_codes = set(params.allowed_lpu_codes)
    allowed_oid_values = set(params.allowed_oid_values)
    subdiv_to_lputype = dict(params.subdiv_type_pairs)

    lpu_errors_count = 0
    oid_errors_count = 0
    subdiv_errors_count = 0
    lputype_fixed_count = 0
    deystvie_fixed_count = 0

    for row in validated_rows:
        row_errors: list[str] = []

        if _fix_deystvie(row):
            deystvie_fixed_count += 1

        lpu_error = _validate_lpu(row, allowed_lpu_codes)
        if lpu_error is not None:
            row_errors.append(lpu_error)
            lpu_errors_count += 1

        oid_error = _validate_oid(row, allowed_oid_values)
        if oid_error is not None:
            row_errors.append(oid_error)
            oid_errors_count += 1

        subdiv_error = _validate_subdiv(row, subdiv_to_lputype)
        if subdiv_error is not None:
            row_errors.append(subdiv_error)
            subdiv_errors_count += 1
        elif _fix_lputype(row, subdiv_to_lputype):
            lputype_fixed_count += 1

        row["result"] = _merge_result_errors(row["result"], row_errors)

    ok_rows_count = sum(1 for row in validated_rows if row["result"] == OK_RESULT)
    error_rows_count = len(validated_rows) - ok_rows_count

    return PostSqlValidationResult(
        rows=validated_rows,
        lpu_errors_count=lpu_errors_count,
        oid_errors_count=oid_errors_count,
        subdiv_errors_count=subdiv_errors_count,
        lputype_fixed_count=lputype_fixed_count,
        deystvie_fixed_count=deystvie_fixed_count,
        ok_rows_count=ok_rows_count,
        error_rows_count=error_rows_count,
    )


def _normalize_row(row: dict[str, Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for field in CSV_RESULT_FIELDS:
        value = row.get(field, "")
        normalized[field] = "" if value is None else str(value)
    return normalized


def _fix_deystvie(row: dict[str, str]) -> bool:
    if row["deystvie"].strip() not in REGISTRATION_ACTIONS:
        return False

    was_changed = row["deystvie"] != "Р"
    row["deystvie"] = "Р"
    return was_changed


def _validate_lpu(row: dict[str, str], allowed_lpu_codes: set[str]) -> str | None:
    lpu = row["LPU"].strip()
    if not lpu:
        return LPU_MISSING_ERROR
    if lpu not in allowed_lpu_codes:
        return LPU_INVALID_ERROR
    return None


def _validate_oid(row: dict[str, str], allowed_oid_values: set[str]) -> str | None:
    oid = row["OID"].strip()
    if not oid:
        return OID_MISSING_ERROR
    if oid not in allowed_oid_values:
        return OID_INVALID_ERROR
    return None


def _validate_subdiv(row: dict[str, str], subdiv_to_lputype: dict[str, str]) -> str | None:
    subdiv = row["SUBDIV"].strip()
    if subdiv not in subdiv_to_lputype:
        return SUBDIV_INVALID_ERROR
    return None


def _fix_lputype(row: dict[str, str], subdiv_to_lputype: dict[str, str]) -> bool:
    expected_lputype = subdiv_to_lputype[row["SUBDIV"].strip()]
    if row["LPUTYPE"].strip() == expected_lputype:
        return False

    row["LPUTYPE"] = expected_lputype
    return True


def _merge_result_errors(current_result: str, new_errors: list[str]) -> str:
    normalized_result = current_result.strip()
    if normalized_result in OK_ALIASES:
        return OK_RESULT if not new_errors else ", ".join(_unique_errors(new_errors))

    result_errors = [part.strip() for part in normalized_result.split(",") if part.strip()]
    for error in new_errors:
        if error not in result_errors:
            result_errors.append(error)
    return ", ".join(result_errors)


def _unique_errors(errors: list[str]) -> list[str]:
    unique: list[str] = []
    for error in errors:
        if error not in unique:
            unique.append(error)
    return unique


def _self_check() -> None:
    params = ProcessingParams(
        csv_path="test.csv",
        output_dir=".",
        mpi=1,
        allowed_lpu_codes=["LPU_OK"],
        allowed_oid_values=["OID_OK"],
        subdiv_type_pairs=[("SUBDIV_OK", "5")],
        genichesk_split_enabled=False,
    )

    base_row = {field: "" for field in CSV_RESULT_FIELDS}
    base_row.update(
        {
            "deystvie": "Р",
            "LPU": "LPU_OK",
            "OID": "OID_OK",
            "SUBDIV": "SUBDIV_OK",
            "LPUTYPE": "5",
            "result": "",
        }
    )

    valid_result = apply_post_sql_validations([base_row], params)
    assert valid_result.rows[0]["result"] == OK_RESULT
    assert valid_result.ok_rows_count == 1

    invalid_lpu_row = dict(base_row, LPU="BAD", result="")
    invalid_lpu_result = apply_post_sql_validations([invalid_lpu_row], params)
    assert LPU_INVALID_ERROR in invalid_lpu_result.rows[0]["result"]

    invalid_oid_row = dict(base_row, OID="BAD", result="")
    invalid_oid_result = apply_post_sql_validations([invalid_oid_row], params)
    assert OID_INVALID_ERROR in invalid_oid_result.rows[0]["result"]

    invalid_subdiv_row = dict(base_row, SUBDIV="BAD", result="")
    invalid_subdiv_result = apply_post_sql_validations([invalid_subdiv_row], params)
    assert SUBDIV_INVALID_ERROR in invalid_subdiv_result.rows[0]["result"]

    lputype_row = dict(base_row, LPUTYPE="1", result="")
    lputype_result = apply_post_sql_validations([lputype_row], params)
    assert lputype_result.rows[0]["LPUTYPE"] == "5"
    assert lputype_result.lputype_fixed_count == 1

    deystvie_rows = [dict(base_row, deystvie="p"), dict(base_row, deystvie="р")]
    deystvie_result = apply_post_sql_validations(deystvie_rows, params)
    assert all(row["deystvie"] == "Р" for row in deystvie_result.rows)
    assert deystvie_result.deystvie_fixed_count == 2

    ok_result = apply_post_sql_validations([dict(base_row, result="OK")], params)
    assert ok_result.rows[0]["result"] == OK_RESULT

    duplicate_error_row = dict(base_row, LPU="BAD", result=LPU_INVALID_ERROR)
    duplicate_error_result = apply_post_sql_validations([duplicate_error_row], params)
    assert duplicate_error_result.rows[0]["result"].count(LPU_INVALID_ERROR) == 1


if __name__ == "__main__":
    _self_check()
    print("post_sql_validations self-check ok")
