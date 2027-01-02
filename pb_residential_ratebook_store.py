"""Persistent SQLite Company Ratebook, Estimator Sign-Off, Review Actions & L/M/S Costing Store (Item #9, T45, T59, T60).

Stores:
- Custom trade unit rates + optional Labour / Material / Subcontract split, waste %, and markup % (T59)
- Supplier price-list import version audit history (T60)
- Company profile (company name, ABN, licence, phone, email, terms, logo path) for Client Quotes (T61)
- Estimator Sign-Off records bound to source PDF SHA-256 + locked wall inventory SHA-256
- 1-click Estimator Review Overlay confirm/dismiss actions (T45)
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Optional

from pb_data_dir import planreader_data_dir
from pb_region import current

DEFAULT_RATEBOOK_DB = planreader_data_dir() / "company_ratebook.db"


def _connect(db_path: Path | str = DEFAULT_RATEBOOK_DB) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.execute(
        """CREATE TABLE IF NOT EXISTS company_trade_rates (
            rate_key TEXT PRIMARY KEY,
            unit_rate REAL NOT NULL,
            labour_rate REAL,
            material_rate REAL,
            subcontract_rate REAL,
            waste_pct REAL NOT NULL DEFAULT 0.0,
            markup_pct REAL NOT NULL DEFAULT 0.0,
            supplier TEXT NOT NULL DEFAULT '',
            company_id TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )"""
    )
    # Backwards-compatible migration for existing DBs created before T59 / AG23
    cols = {row[1] for row in con.execute("PRAGMA table_info(company_trade_rates)").fetchall()}
    for col, ddl in (
        ("labour_rate", "REAL"),
        ("material_rate", "REAL"),
        ("subcontract_rate", "REAL"),
        ("waste_pct", "REAL NOT NULL DEFAULT 0.0"),
        ("markup_pct", "REAL NOT NULL DEFAULT 0.0"),
        ("supplier", "TEXT NOT NULL DEFAULT ''"),
        ("company_id", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in cols:
            con.execute(f"ALTER TABLE company_trade_rates ADD COLUMN {col} {ddl}")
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
            signoff_digest TEXT NOT NULL DEFAULT '',
            company_id TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (source_sha256, wall_inventory_sha256)
        )"""
    )
    so_cols = {row[1] for row in con.execute("PRAGMA table_info(estimator_signoffs)").fetchall()}
    for col, ddl in (
        ("signoff_digest", "TEXT NOT NULL DEFAULT ''"),
        ("company_id", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in so_cols:
            con.execute(f"ALTER TABLE estimator_signoffs ADD COLUMN {col} {ddl}")
    con.execute(
        """CREATE TABLE IF NOT EXISTS estimator_review_actions (
            source_sha256 TEXT NOT NULL,
            item_key TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (source_sha256, item_key)
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS supplier_import_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name TEXT NOT NULL,
            file_name TEXT NOT NULL,
            rows_imported INTEGER NOT NULL,
            imported_at TEXT NOT NULL
        )"""
    )
    con.commit()
    return con


def load_saved_ratebook(db_path: Path | str = DEFAULT_RATEBOOK_DB) -> dict[str, Any]:
    """Load all persisted company rate overrides, L/M/S breakdowns, company profile, and pricing defaults."""
    con = _connect(db_path)
    try:
        rows = con.execute(
            """SELECT rate_key, unit_rate, labour_rate, material_rate, subcontract_rate, waste_pct, markup_pct, supplier
               FROM company_trade_rates"""
        ).fetchall()
        settings = {
            str(k): str(v)
            for k, v in con.execute("SELECT setting_key, setting_value FROM company_pricing_settings").fetchall()
        }
    finally:
        con.close()

    rates: dict[str, float] = {}
    lms_splits: dict[str, dict[str, Any]] = {}
    for rk, ur, lr, mr, sr, wp, mp, sup in rows:
        k = str(rk)
        rates[k] = float(ur)
        lms_splits[k] = {
            "unit_rate": float(ur),
            "labour_rate": float(lr) if lr is not None else None,
            "material_rate": float(mr) if mr is not None else None,
            "subcontract_rate": float(sr) if sr is not None else None,
            "waste_pct": float(wp or 0.0),
            "markup_pct": float(mp or 0.0),
            "supplier": str(sup or ""),
        }
    return {
        "rate_overrides": rates,
        "lms_splits": lms_splits,
        "margin_pct": float(settings.get("margin_pct", "0.0")),
        "gst_pct": float(settings["gst_pct"]) if settings.get("gst_pct") else current().tax_percent,
        "stud_spacing_override_mm": int(settings["stud_spacing_override_mm"]) if settings.get("stud_spacing_override_mm", "").isdigit() else None,
        "company_name": settings.get("company_name", "PlanReader Estimating"),
        "company_abn": settings.get("company_abn", ""),
        "company_licence": settings.get("company_licence", ""),
        "company_phone": settings.get("company_phone", ""),
        "company_email": settings.get("company_email", ""),
        "company_terms": settings.get("company_terms", "Quote valid for 30 days. Subject to site inspection and final engineering."),
    }


def save_company_ratebook(
    rate_overrides: Mapping[str, float],
    *,
    margin_pct: Optional[float] = None,
    gst_pct: Optional[float] = None,
    stud_spacing_override_mm: Optional[int] = None,
    company_name: Optional[str] = None,
    company_profile: Optional[Mapping[str, str]] = None,
    lms_overrides: Optional[Mapping[str, Mapping[str, Any]]] = None,
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> int:
    """Persist custom trade rates, L/M/S splits, waste/markup %, and pricing defaults to SQLite."""
    ts = datetime.now(timezone.utc).isoformat()
    con = _connect(db_path)
    saved = 0
    try:
        for rk, rv in rate_overrides.items():
            if isinstance(rv, (int, float)) and rv >= 0:
                lms = (lms_overrides or {}).get(str(rk)) or {}
                lr = lms.get("labour_rate")
                mr = lms.get("material_rate")
                sr = lms.get("subcontract_rate")
                wp = float(lms.get("waste_pct") or 0.0)
                mp = float(lms.get("markup_pct") or 0.0)
                sup = str(lms.get("supplier") or "")
                con.execute(
                    """INSERT INTO company_trade_rates(
                           rate_key, unit_rate, labour_rate, material_rate, subcontract_rate,
                           waste_pct, markup_pct, supplier, updated_at
                       ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(rate_key) DO UPDATE SET
                           unit_rate=excluded.unit_rate,
                           labour_rate=COALESCE(excluded.labour_rate, company_trade_rates.labour_rate),
                           material_rate=COALESCE(excluded.material_rate, company_trade_rates.material_rate),
                           subcontract_rate=COALESCE(excluded.subcontract_rate, company_trade_rates.subcontract_rate),
                           waste_pct=excluded.waste_pct,
                           markup_pct=excluded.markup_pct,
                           supplier=CASE WHEN excluded.supplier != '' THEN excluded.supplier ELSE company_trade_rates.supplier END,
                           updated_at=excluded.updated_at""",
                    (
                        str(rk), round(float(rv), 2),
                        round(float(lr), 2) if isinstance(lr, (int, float)) else None,
                        round(float(mr), 2) if isinstance(mr, (int, float)) else None,
                        round(float(sr), 2) if isinstance(sr, (int, float)) else None,
                        round(max(0.0, wp), 2), round(max(0.0, mp), 2), sup, ts,
                    ),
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
        for k, v in (company_profile or {}).items():
            if k in ("company_name", "company_abn", "company_licence", "company_phone", "company_email", "company_terms"):
                kv_pairs.append((k, str(v).strip()))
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


# ---------------------------------------------------------------------------
# T60: Supplier price-list CSV / Excel importer
# ---------------------------------------------------------------------------
def import_supplier_price_list(
    file_bytes: bytes,
    file_name: str,
    *,
    supplier_name: str = "Supplier Import",
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Import supplier CSV or XLSX rate sheet into company_ratebook.db with version audit log."""
    rows: list[dict[str, Any]] = []
    lower = file_name.lower()
    if lower.endswith(".xlsx"):
        import openpyxl  # type: ignore
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        ws = wb.active
        header = [str(c.value or "").strip().lower() for c in next(ws.iter_rows(min_row=1, max_row=1))]
        for r in ws.iter_rows(min_row=2, values_only=True):
            if not any(v is not None for v in r):
                continue
            rows.append({header[i]: r[i] for i in range(min(len(header), len(r)))})
    else:
        text = file_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            rows.append({str(k or "").strip().lower(): v for k, v in r.items()})

    rate_overrides: dict[str, float] = {}
    lms_overrides: dict[str, dict[str, Any]] = {}
    for r in rows:
        rk = str(r.get("rate_key") or r.get("code") or r.get("sku") or "").strip()
        if not rk:
            continue

        def _f(key: str) -> Optional[float]:
            v = r.get(key)
            if v is None or str(v).strip() == "":
                return None
            try:
                return float(str(v).replace("$", "").replace(",", "").strip())
            except ValueError:
                return None

        lr = _f("labour_rate")
        mr = _f("material_rate")
        sr = _f("subcontract_rate")
        ur = _f("unit_rate")
        if ur is None:
            parts = [v for v in (lr, mr, sr) if v is not None]
            ur = sum(parts) if parts else None
        if ur is None or ur < 0:
            continue
        rate_overrides[rk] = ur
        lms_overrides[rk] = {
            "labour_rate": lr,
            "material_rate": mr,
            "subcontract_rate": sr,
            "waste_pct": _f("waste_pct") or 0.0,
            "markup_pct": _f("markup_pct") or 0.0,
            "supplier": str(r.get("supplier") or supplier_name).strip(),
        }

    saved = save_company_ratebook(rate_overrides, lms_overrides=lms_overrides, db_path=db_path)
    ts = datetime.now(timezone.utc).isoformat()
    con = _connect(db_path)
    try:
        con.execute(
            "INSERT INTO supplier_import_history(supplier_name, file_name, rows_imported, imported_at) VALUES(?, ?, ?, ?)",
            (str(supplier_name), str(file_name), saved, ts),
        )
        con.commit()
    finally:
        con.close()
    return {
        "supplier_name": supplier_name,
        "file_name": file_name,
        "rows_imported": saved,
        "imported_keys": sorted(rate_overrides.keys()),
        "imported_at": ts,
    }


# ---------------------------------------------------------------------------
# T45: 1-click Estimator Review Overlay confirm/dismiss persistence
# ---------------------------------------------------------------------------
def record_estimator_review_action(
    *,
    source_sha256: str,
    item_key: str,
    action: str,
    note: str = "",
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Persist estimator 1-click confirm/dismiss action for a flagged review item."""
    act = str(action or "confirmed").strip().lower()
    if act not in ("confirmed", "dismissed", "pending"):
        raise ValueError(f"Unsupported review action: {act}")
    ts = datetime.now(timezone.utc).isoformat()
    con = _connect(db_path)
    try:
        con.execute(
            """INSERT INTO estimator_review_actions(source_sha256, item_key, action, note, updated_at)
               VALUES(?, ?, ?, ?, ?)
               ON CONFLICT(source_sha256, item_key) DO UPDATE SET
                   action=excluded.action, note=excluded.note, updated_at=excluded.updated_at""",
            (str(source_sha256), str(item_key), act, str(note or ""), ts),
        )
        con.commit()
    finally:
        con.close()
    return {"source_sha256": str(source_sha256), "item_key": str(item_key), "action": act, "note": str(note or ""), "updated_at": ts}


def list_estimator_review_actions(
    *,
    source_sha256: str,
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, dict[str, str]]:
    """Load persisted confirm/dismiss review states for a source PDF SHA-256."""
    con = _connect(db_path)
    try:
        rows = con.execute(
            "SELECT item_key, action, note, updated_at FROM estimator_review_actions WHERE source_sha256=?",
            (str(source_sha256),),
        ).fetchall()
    finally:
        con.close()
    return {
        str(k): {"action": str(a), "note": str(n), "updated_at": str(u)}
        for k, a, n, u in rows
    }


def _compute_signoff_digest(
    source_sha256: str,
    wall_inventory_sha256: str,
    estimator_name: str,
    status: str,
    signed_at: str,
    *,
    company_id: str = "",
    user_id: str = "",
) -> str:
    if company_id or user_id:
        payload = (
            f"planreader-signoff-v2|{source_sha256}|{wall_inventory_sha256}|"
            f"{estimator_name}|{status}|{signed_at}|{company_id}|{user_id}"
        )
    else:
        payload = f"planreader-signoff-v1|{source_sha256}|{wall_inventory_sha256}|{estimator_name}|{status}|{signed_at}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_estimator_signoff(
    *,
    source_sha256: str,
    wall_inventory_sha256: str,
    estimator_name: str,
    approved: bool = True,
    notes: str = "",
    company_id: str = "",
    user_id: str = "",
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Record or revoke tamper-evident estimator sign-off bound to the exact PDF, locked wall SHA, and tenant scope (AG03/AG23)."""
    if not str(source_sha256).strip() or not str(wall_inventory_sha256).strip():
        raise ValueError("source_sha256 and wall_inventory_sha256 are required for estimator sign-off")
    ts = datetime.now(timezone.utc).isoformat()
    est_name = str(estimator_name or "Estimator").strip() or "Estimator"
    comp_id = str(company_id or "").strip()
    usr_id = str(user_id or "").strip()
    status = "APPROVED_FOR_QUOTE" if approved else "REVIEW_ONLY"
    digest = _compute_signoff_digest(
        str(source_sha256),
        str(wall_inventory_sha256),
        est_name,
        status,
        ts,
        company_id=comp_id,
        user_id=usr_id,
    )
    con = _connect(db_path)
    try:
        con.execute(
            """INSERT INTO estimator_signoffs(
                   source_sha256, wall_inventory_sha256, estimator_name, status,
                   notes, signed_at, signoff_digest, company_id, user_id
               )
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_sha256, wall_inventory_sha256) DO UPDATE SET
                 estimator_name=excluded.estimator_name,
                 status=excluded.status,
                 notes=excluded.notes,
                 signed_at=excluded.signed_at,
                 signoff_digest=excluded.signoff_digest,
                 company_id=excluded.company_id,
                 user_id=excluded.user_id""",
            (str(source_sha256), str(wall_inventory_sha256), est_name, status, str(notes or ""), ts, digest, comp_id, usr_id),
        )
        con.commit()
    finally:
        con.close()
    return {
        "source_sha256": str(source_sha256),
        "wall_inventory_sha256": str(wall_inventory_sha256),
        "estimator_name": est_name,
        "status": status,
        "approved_for_quote": approved,
        "signoff_digest": digest,
        "signoff_integrity_valid": True,
        "company_id": comp_id,
        "user_id": usr_id,
        "notes": str(notes or ""),
        "signed_at": ts,
    }


def get_estimator_signoff(
    *,
    source_sha256: str,
    wall_inventory_sha256: str,
    company_id: str = "",
    user_id: str = "",
    db_path: Path | str = DEFAULT_RATEBOOK_DB,
) -> dict[str, Any]:
    """Retrieve and cryptographically verify sign-off integrity for the exact source PDF, locked wall SHA, and tenant scope (AG03/AG23)."""
    con = _connect(db_path)
    try:
        row = con.execute(
            """SELECT estimator_name, status, notes, signed_at, signoff_digest, company_id, user_id
               FROM estimator_signoffs
               WHERE source_sha256=? AND wall_inventory_sha256=?""",
            (str(source_sha256), str(wall_inventory_sha256)),
        ).fetchone()
    finally:
        con.close()
    if not row:
        return {
            "status": "REVIEW_ONLY",
            "approved_for_quote": False,
            "signoff_integrity_valid": False,
            "signoff_digest": "",
            "estimator_name": None,
            "company_id": "",
            "user_id": "",
            "notes": "",
            "signed_at": None,
        }
    est_name = str(row[0])
    status = str(row[1])
    notes = str(row[2])
    signed_at = str(row[3])
    stored_digest = str(row[4] or "")
    stored_company_id = str(row[5] or "")
    stored_user_id = str(row[6] or "")
    req_company_id = str(company_id or "").strip()
    req_user_id = str(user_id or "").strip()
    tenant_ok = True
    if req_company_id and stored_company_id != req_company_id:
        tenant_ok = False
    if req_user_id and stored_user_id != req_user_id:
        tenant_ok = False
    expected_digest = _compute_signoff_digest(
        str(source_sha256),
        str(wall_inventory_sha256),
        est_name,
        status,
        signed_at,
        company_id=stored_company_id,
        user_id=stored_user_id,
    )
    # Backwards-compat: if pre-AG03 row has empty digest, fail closed on quote approval until re-signed
    integrity_ok = bool(stored_digest) and (stored_digest == expected_digest) and tenant_ok
    return {
        "status": status if integrity_ok else ("REVIEW_ONLY_TENANT_MISMATCH" if not tenant_ok else "REVIEW_ONLY_TAMPER_OR_UNSIGNED"),
        "approved_for_quote": (status == "APPROVED_FOR_QUOTE") and integrity_ok,
        "signoff_integrity_valid": integrity_ok,
        "signoff_digest": stored_digest,
        "estimator_name": est_name if tenant_ok else None,
        "company_id": stored_company_id if tenant_ok else "",
        "user_id": stored_user_id if tenant_ok else "",
        "notes": notes if tenant_ok else "",
        "signed_at": signed_at if tenant_ok else None,
    }
