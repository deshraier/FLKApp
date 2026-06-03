from __future__ import annotations

from app.services.validation_params import ProcessingParams


class FlkRunner:
    """Будущий координатор обработки ФЛК."""

    def run(self, params: ProcessingParams) -> None:
        raise NotImplementedError("Реальная обработка ФЛК пока не реализована.")
