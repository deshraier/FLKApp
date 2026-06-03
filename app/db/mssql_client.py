from __future__ import annotations

import re

import pyodbc

from app.db.connection import MssqlConnectionSettings


class MssqlClient:
    def __init__(self, settings: MssqlConnectionSettings) -> None:
        self.settings = settings

    def open_connection(self) -> pyodbc.Connection:
        try:
            return pyodbc.connect(self.settings.build_connection_string(), timeout=5)
        except pyodbc.Error as exc:
            safe_message = self._sanitize_error_message(str(exc))
            raise RuntimeError(
                "Не удалось открыть подключение к БД. "
                "Проверьте параметры server, database, username и driver в settings.local.yaml. "
                f"Техническая ошибка: {safe_message}"
            ) from exc

    def test_connection(self) -> bool:
        connection: pyodbc.Connection | None = None
        cursor: pyodbc.Cursor | None = None
        try:
            connection = self.open_connection()
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
        except pyodbc.Error as exc:
            safe_message = self._sanitize_error_message(str(exc))
            raise RuntimeError(
                "Не удалось проверить подключение к БД. "
                "Проверьте параметры server, database, username и driver в settings.local.yaml. "
                f"Техническая ошибка: {safe_message}"
            ) from exc
        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None:
                connection.close()

        if row is None or row[0] != 1:
            raise RuntimeError("Подключение к БД выполнено, но проверочный запрос SELECT 1 не вернул ожидаемый результат.")

        return True

    def _sanitize_error_message(self, message: str) -> str:
        sanitized = re.sub(r"PWD\s*=\s*[^;]*", "PWD=***", message, flags=re.IGNORECASE)
        sanitized = re.sub(r"Password\s*=\s*[^;]*", "Password=***", sanitized, flags=re.IGNORECASE)
        if self.settings.password:
            sanitized = sanitized.replace(self.settings.password, "***")
        return sanitized
