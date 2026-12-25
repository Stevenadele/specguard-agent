from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import settings

_FORBIDDEN_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)


@dataclass
class SQLResult:
    ok: bool
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    latency_ms: float
    error: str | None = None


class SQLSandbox:
    """Read-only SQL execution sandbox with DDL/DML guardrails and row limits."""

    def __init__(self, db_path: Path | None = None, max_rows: int | None = None) -> None:
        self.db_path = db_path or settings.warehouse_db_path
        self.max_rows = max_rows or settings.sandbox_max_rows

    @staticmethod
    def validate_sql(sql: str) -> str | None:
        stripped = sql.strip().rstrip(";").strip()
        if not stripped:
            return "Empty SQL query."
        if ";" in stripped:
            return "Multiple SQL statements are prohibited in sandbox."
        if not re.match(r"^(SELECT|WITH)\b", stripped, re.IGNORECASE):
            return "Only read-only SELECT / WITH queries are permitted."
        if _FORBIDDEN_SQL.search(stripped):
            return "Query contains forbidden mutating or administrative SQL keyword."
        return None

    def execute(self, sql: str) -> SQLResult:
        start = time.perf_counter()
        err = self.validate_sql(sql)
        if err:
            return SQLResult(
                ok=False,
                sql=sql,
                columns=[],
                rows=[],
                row_count=0,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=err,
            )

        if not self.db_path.exists():
            return SQLResult(
                ok=False,
                sql=sql,
                columns=[],
                rows=[],
                row_count=0,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Warehouse database not found at {self.db_path}",
            )

        uri = f"file:{self.db_path.resolve()}?mode=ro"
        try:
            with sqlite3.connect(uri, uri=True, timeout=settings.sandbox_timeout_sec) as conn:
                conn.row_factory = sqlite3.Row
                cur = conn.execute(sql.strip().rstrip(";"))
                fetched = cur.fetchmany(self.max_rows)
                columns = [desc[0] for desc in cur.description] if cur.description else []
                rows = [dict(r) for r in fetched]
            return SQLResult(
                ok=True,
                sql=sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            )
        except sqlite3.Error as exc:
            return SQLResult(
                ok=False,
                sql=sql,
                columns=[],
                rows=[],
                row_count=0,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=str(exc),
            )
