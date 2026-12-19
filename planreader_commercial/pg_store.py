"""PostgreSQL / SQLite Dual-Backend Database Adapter for Render Production SaaS."""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any


def detect_database_backend(database_url: str | None = None) -> dict[str, Any]:
    """Detect whether production PostgreSQL (JOBHUB_DATABASE_URL) or local SQLite is active."""
    url = (database_url or os.environ.get("JOBHUB_DATABASE_URL") or "").strip()
    if url.startswith(("postgres://", "postgresql://")):
        return {"backend": "postgresql", "configured": True, "redacted_target": _redact_db_url(url)}
    return {"backend": "sqlite", "configured": True, "redacted_target": "local-sqlite"}


def _redact_db_url(url: str) -> str:
    return re.sub(r"://([^:]+):([^@]+)@", r"://\1:***@", url)


def translate_sqlite_ddl_to_postgres(sql: str) -> str:
    """Translate PlanReader SQLite DDL cleanly into PostgreSQL-compatible DDL."""
    out = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "SERIAL PRIMARY KEY", sql, flags=re.IGNORECASE)
    out = re.sub(r"\bREAL\b", "DOUBLE PRECISION", out, flags=re.IGNORECASE)
    return out


def translate_qmark_params_to_pyformat(sql: str) -> str:
    """Convert SQLite '?' placeholders to psycopg '%s' placeholders outside string literals."""
    result: list[str] = []
    in_single = False
    for ch in sql:
        if ch == "'":
            in_single = not in_single
            result.append(ch)
        elif ch == "?" and not in_single:
            result.append("%s")
        else:
            result.append(ch)
    return "".join(result)


def probe_database_health(*, sqlite_fallback_path: Path | str, database_url: str | None = None) -> dict[str, Any]:
    """Run a non-destructive SELECT 1 health check against PostgreSQL (if configured) or SQLite."""
    info = detect_database_backend(database_url)
    url = (database_url or os.environ.get("JOBHUB_DATABASE_URL") or "").strip()
    if info["backend"] == "postgresql":
        try:
            import psycopg  # type: ignore[import-not-found]

            with psycopg.connect(url, connect_timeout=5) as conn:
                row = conn.execute("SELECT 1").fetchone()
            return {"ok": bool(row and row[0] == 1), **info}
        except Exception as exc:
            return {"ok": False, "error": str(exc), **info}

    try:
        p = Path(sqlite_fallback_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(p) as conn:
            row = conn.execute("SELECT 1").fetchone()
        return {"ok": bool(row and row[0] == 1), **info}
    except Exception as exc:
        return {"ok": False, "error": str(exc), **info}
