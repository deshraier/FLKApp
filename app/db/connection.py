from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MssqlConnectionSettings:
    server: str
    database: str
    username: str
    password: str
    driver: str

    def build_connection_string(self) -> str:
        return (
            f"DRIVER={{{self.driver}}};"
            f"SERVER={self.server};"
            f"DATABASE={self.database};"
            f"UID={self.username};"
            f"PWD={self.password};"
            "TrustServerCertificate=yes;"
        )
