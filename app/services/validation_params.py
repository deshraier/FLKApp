from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessingParams:
    csv_path: str
    output_dir: str
    mpi: int
    allowed_lpu_codes: list[str]
    allowed_oid_values: list[str]
    subdiv_type_pairs: list[tuple[str, str]]
    genichesk_split_enabled: bool
