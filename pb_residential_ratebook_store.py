"""Persistent SQLite Company Ratebook & Estimator Sign-Off Store (Item #9).

Stores the builder/estimator's custom trade unit rates, default margin %, and GST %
persistently across jobs and app restarts, plus simple estimator sign-off records
binding a verified source SHA-256 and locked wall inventory SHA-256 to an approval.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Optional

DEFAULT_RATEBOOK_DB = Path(__file__).resolve().parent / "planreader_data" / "company_ratebook.db"


def _connect(db_path: Path | str = DEFAULT_RATEBOOK_DB) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.execute(
        """CREATE TABLE IF NOT EXISTS company_trade_rates (
            rate_key TEXT PRIMARY KEY,
            unit_rate REAL NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS company_pricing_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS estimator_signoffs (
            source_sha256 TEXT NOT NULL,
            wall_inventory_sha256 TEXT NOT NULL,
            estimator_name TEXT NOT NULL,
            status TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            signed_at TEXT NOT NULL,
            PRIMARY KEY (source_sha256, wall_inventory_sha256)
        )"""
    )
    con.commit()
    return con


def load_saved_ratebook(db_path: Path | str = DEFAULT_RATEBOOK_DB) -> dict[str, Any]:
    """Load all persisted company rate overrides and pricing defaults."""
    con = _connect(db_path)
    try:
        rates = {
            str(k): float(v)
            for k, v in con.execute("SELECT rate_key, unit_rate FROM company_trade_rates").fetchall()
        }
        settings = {
            str(k): str(v)
            for k, v in con.execute("SELECT setting_key, setting_value FROM company_pricing_settings").fetchall()
        }
    finally:
        con.close()
    return {
        "rate_overrides": rates,
        "margin_pct": float(settings.get("margin_pct", "0.0")),
        "gst_pct": float(settings.get("gst_pct", "10.0")),
        "stud_spacing_override_mm": int(settings["stud_spacing_override_mm"]) if settings.get("stud_spacing_override_mm", "").isdigit() else None,
        "company_name": settings.get("company_name", "PlanReader Estimating"),
    }


def save_company_ratebook(
    rate_overrides: Mapping[str, float],
    *,
    margin_pct: Optional[float] = None,
    gst_pct: Optional[float] = None,
    stud_spacing_override_mm: Optional[int] = None,
    company_name: Optional[str] = None,
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> int:
    """Persist custom trade rates and pricing defaults to SQLite."""
    ts = datetime.now(timezone.utc).isoformat()
    con = _connect(db_path)
    saved = 0
    try:
        for rk, rv in rate_overrides.items():
            if isinstance(rv, (int, float)) and rv >= 0:
                con.execute(
                    """INSERT INTO company_trade_rates(rate_key, unit_rate, updated_at)
                       VALUES(?, ?, ?)
                       ON CONFLICT(rate_key) DO UPDATE SET unit_rate=excluded.unit_rate, updated_at=excluded.updated_at""",
                    (str(rk), round(float(rv), 2), ts),
                )
                saved += 1
        kv_pairs: list[tuple[str, str]] = []
        if margin_pct is not None:
            kv_pairs.append(("margin_pct", str(round(max(0.0, float(margin_pct)), 2))))
        if gst_pct is not None:
            kv_pairs.append(("gst_pct", str(round(max(0.0, float(gst_pct)), 2))))
        if stud_spacing_override_mm is not None:
            kv_pairs.append(("stud_spacing_override_mm", str(int(stud_spacing_override_mm)) if stud_spacing_override_mm in (450, 600) else ""))
        if company_name is not None:
            kv_pairs.append(("company_name", str(company_name).strip()))
        for sk, sv in kv_pairs:
            con.execute(
                """INSERT INTO company_pricing_settings(setting_key, setting_value, updated_at)
                   VALUES(?, ?, ?)
                   ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value, updated_at=excluded.updated_at""",
                (sk, sv, ts),
            )
        con.commit()
    finally:
        con.close()
    return saved


def record_estimator_signoff(
    *,
    source_sha256: str,
    wall_inventory_sha256: str,
    estimator_name: str,
    approved: bool = True,
    notes: str = "",
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Record or revoke estimator sign-off bound to the exact PDF & locked wall SHA."""
    ts = datetime.now(timezone.utc).isoformat()
    status = "APPROVED_FOR_QUOTE" if approved else "REVIEW_ONLY"
    con = _connect(db_path)
    try:
        con.execute(
            """INSERT INTO estimator_signoffs(source_sha256, wall_inventory_sha256, estimator_name, status, notes, signed_at)
               VALUES(?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_sha256, wall_inventory_sha256) DO UPDATE SET
                 estimator_name=excluded.estimator_name,
                 status=excluded.status,
                 notes=excluded.notes,
                 signed_at=excluded.signed_at""",
            (str(source_sha256), str(wall_inventory_sha256), str(estimator_name or "Estimator").strip(), status, str(notes or ""), ts),
        )
        con.commit()
    finally:
        con.close()
    return {
        "source_sha256": str(source_sha256),
        "wall_inventory_sha256": str(wall_inventory_sha256),
        "estimator_name": str(estimator_name or "Estimator").strip(),
        "status": status,
        "approved_for_quote": approved,
        "notes": str(notes or ""),
        "signed_at": ts,
    }


def get_estimator_signoff(
    *,
    source_sha256: str,
    wall_inventory_sha256: str,
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Retrieve sign-off state for the exact source PDF & locked wall inventory SHA."""
    con = _connect(db_path)
    try:
        row = con.execute(
            """SELECT estimator_name, status, notes, signed_at FROM estimator_signoffs
               WHERE source_sha256=? AND wall_inventory_sha256=?""",
            (str(source_sha256), str(wall_inventory_sha256)),
        ).fetchone()
    finally:
        con.close()
    if not row:
        return {
            "status": "REVIEW_ONLY",
            "approved_for_quote": False,
            "estimator_name": None,
            "notes": "",
            "signed_at": None,
        }
    return {
        "status": str(row[1]),
        "approved_for_quote": str(row[1]) == "APPROVED_FOR_QUOTE",
        "estimator_name": str(row[0]),
        "notes": str(row[2]),
        "signed_at": str(row[3]),
    }
