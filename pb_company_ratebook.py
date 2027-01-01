"""One ratebook per company: read a CSV or Excel price list, show what it would change, then save it for that company only.

Every company has its own database file, named and stamped with the company it belongs to, so no query can reach another company's
rates. Nothing in a file is guessed: a row that does not clearly name one of the app's rates, or whose unit or figures do not make
sense, is listed as not used and the rest still goes in. A rate the file leaves out keeps its saved value.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pb_residential_ratebook_store import _connect, load_saved_ratebook
from pb_data_dir import planreader_data_dir

MAX_BYTES, MAX_ROWS = 5_000_000, 20_000
MAX_RATE, MAX_PERCENT = 1_000_000.0, 100.0
_COLUMNS = {
    "key": ("rate_key", "code", "sku", "item code", "product code"),
    "item": ("item", "description", "trade item", "label", "name"),
    "unit": ("unit", "uom", "units"),
    "unit_rate": ("unit_rate", "rate", "price", "unit price", "cost", "rate (aud)"),
    "labour_rate": ("labour_rate", "labour", "labor"),
    "material_rate": ("material_rate", "material", "materials"),
    "subcontract_rate": ("subcontract_rate", "subcontract", "subcontractor"),
    "waste_pct": ("waste_pct", "waste", "wastage"),
    "markup_pct": ("markup_pct", "markup", "margin_pct", "margin"),
    "supplier": ("supplier", "supplier name"),
}
_SPLIT = ("labour_rate", "material_rate", "subcontract_rate")
_UNITS = {"m2": "m2", "sqm": "m2", "m": "lm", "lm": "lm", "lin m": "lm", "no": "no", "ea": "no", "each": "no", "item": "no"}
_WHOLE_JOB = {"margin", "margin_pct", "company margin", "overall margin"}


def company_ratebook_path(scope: tuple[str, str, str] | None, *, base: Path | str | None = None) -> Path:
    """The company's own ratebook file. Everyone signed in to that company uses the same one, and nobody else can."""
    if not scope or not str(scope[0]).strip():
        raise PermissionError("Sign in with a company login to use its ratebook")
    company = str(scope[0]).strip()
    root = Path(base) if base is not None else planreader_data_dir() / "company_ratebooks"
    root.mkdir(parents=True, exist_ok=True)
    path = root / (hashlib.sha256(json.dumps(["company", company]).encode()).hexdigest() + ".db")
    con = _connect(path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS company_owner (id INTEGER PRIMARY KEY CHECK(id=1), company_id TEXT NOT NULL)")
        con.execute("INSERT OR IGNORE INTO company_owner VALUES (1, ?)", (company,))
        con.commit()
        if con.execute("SELECT company_id FROM company_owner WHERE id=1").fetchone() != (company,):
            raise PermissionError("This ratebook belongs to another company")
    finally:
        con.close()
    return path


def _plain(value: Any) -> str:
    return re.sub(r"[\s_]+", " ", str(value if value is not None else "").replace("%", " ").strip().lower()).strip()


def _unit(value: Any) -> str:
    said = _plain(value).replace("²", "2").rstrip(".")
    return _UNITS.get(said, said)


def _number(value: Any) -> float | None:
    """A figure as typed ("$1,250.00", "10%"); None when blank. Raises ValueError for anything else."""
    if value is None or isinstance(value, bool) or str(value).strip() == "":
        return None
    found = float(value) if isinstance(value, (int, float)) else float(re.sub(r"(?i)aud|[$,%\s]", "", str(value)))
    if not math.isfinite(found):
        raise ValueError("not a number")
    return found


def _rows(data: bytes, name: str) -> Iterable[tuple[int, list[Any]]]:
    lower = str(name).lower()
    if len(data) > MAX_BYTES:
        raise ValueError("That file is larger than 5 MB. Save only the price list and try again.")
    if lower.endswith(".xlsx"):
        import zipfile

        import openpyxl

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as packed:
                if sum(i.file_size for i in packed.infolist()) > 20 * MAX_BYTES:
                    raise ValueError("That workbook is too large to open.")
            sheet = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True).worksheets[0]
        except (zipfile.BadZipFile, KeyError, OSError) as exc:
            raise ValueError("That file could not be opened as an Excel workbook.") from exc
        for at, row in enumerate(sheet.iter_rows(), start=1):
            # Excel keeps a cell shown as 10% as 0.1
            yield at, [c.value * 100.0 if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)
                       and "%" in str(getattr(c, "number_format", "") or "") else c.value for c in row]
    elif lower.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        yield from enumerate(csv.reader(io.StringIO(text)), start=1)
    else:
        raise ValueError("Use a .csv or .xlsx file.")


def read_price_list(data: bytes, name: str, *, supplier: str = "", known: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """The rates a price list gives, and every row that was not used with the reason. Saves nothing."""
    if known is None:
        from pb_residential_roof_exterior_costing import (
            DEFAULT_EDITABLE_TRADE_RATES_AUD as known,
        )
    by_label = {_plain(meta["label"]): key for key, meta in known.items()}
    by_key = {_plain(key): key for key in known}
    names = {_plain(alias): column for column, aliases in _COLUMNS.items() for alias in aliases}
    where: dict[str, int] | None = None
    rates: dict[str, dict[str, Any]] = {}
    problems: list[dict[str, Any]] = []
    margin: float | None = None
    clashing: set[str] = set()
    for at, row in _rows(data, name):
        if at > MAX_ROWS:
            raise ValueError(f"That file has more than {MAX_ROWS:,} rows.")
        if where is None:
            found: dict[str, int] = {}
            for i, cell in enumerate(row):
                column = names.get(_plain(cell))
                if column:
                    found.setdefault(column, i)
            if {"key", "item"} & set(found) and {"unit_rate", "waste_pct", "markup_pct", *_SPLIT} & set(found):
                where = found
            continue
        got = {c: row[i] if i < len(row) else None for c, i in where.items()}
        if not any(str(v if v is not None else "").strip() for v in got.values()):
            continue
        said = str(got.get("key") or got.get("item") or "").strip()

        def refuse(why: str, at: int = at, said: str = said) -> None:
            problems.append({"Row": at, "Item": said, "Not used because": why})

        try:
            figures = {c: _number(got.get(c)) for c in ("unit_rate", "waste_pct", "markup_pct", *_SPLIT)}
        except ValueError:
            refuse("a rate or percentage is not a number")
            continue
        if _plain(said) in _WHOLE_JOB:
            value = figures["markup_pct"] if figures["markup_pct"] is not None else figures["unit_rate"]
            if value is None or not 0.0 <= value <= MAX_PERCENT:
                refuse("the margin must be between 0 and 100")
            else:
                margin = value
            continue
        key = by_key.get(_plain(got.get("key"))) or by_label.get(_plain(got.get("item"))) or by_key.get(_plain(got.get("item")))
        if key is None:
            refuse("it does not match any rate in the app")
            continue
        if _plain(got.get("unit")) and _unit(got["unit"]) != _unit(known[key]["unit"]):
            refuse(f"it is priced per {got['unit']}, but the app measures it per {known[key]['unit']}")
            continue
        if any(v is not None and not 0.0 <= v <= MAX_RATE for v in (figures["unit_rate"], *(figures[c] for c in _SPLIT))):
            refuse("a rate is below zero or far too large")
            continue
        if any(figures[c] is not None and not 0.0 <= figures[c] <= MAX_PERCENT for c in ("waste_pct", "markup_pct")):
            refuse("waste and margin must be between 0 and 100")
            continue
        split = [figures[c] for c in _SPLIT if figures[c] is not None]
        if split:
            if figures["unit_rate"] is None:
                figures["unit_rate"] = sum(split)
            elif abs(figures["unit_rate"] - sum(split)) > 0.011:
                refuse("its labour, material and subcontract rates do not add up to its rate")
                continue
        if all(v is None for v in figures.values()):
            refuse("it has no rate or percentage")
            continue
        figures["supplier"] = str(got.get("supplier") or supplier or "").strip()[:120]
        if key in clashing or (key in rates and {c: rates[key][c] for c in figures if c != "supplier"} != {c: figures[c] for c in figures if c != "supplier"}):
            refuse("the file prices this item more than once, differently")
            clashing.add(key)
            rates.pop(key, None)
            continue
        rates[key] = figures
    if where is None:
        raise ValueError("No headings were found. The file needs an item or rate_key column and a rate, waste or margin column.")
    return {"rates": rates, "margin_pct": margin, "problems": problems, "file_name": str(name), "supplier": str(supplier or "")}


def changes_from(read: Mapping[str, Any], saved: Mapping[str, Any], known: Mapping[str, Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Old and new figures side by side, for the estimator to check before saving."""
    if known is None:
        from pb_residential_roof_exterior_costing import (
            DEFAULT_EDITABLE_TRADE_RATES_AUD as known,
        )
    out = []
    for key, new in read["rates"].items():
        old = (saved.get("lms_splits") or {}).get(key) or {}
        now = (saved.get("rate_overrides") or {}).get(key, float(known[key]["rate"]))
        out.append({"Item": known[key]["label"], "Unit": known[key]["unit"], "Rate now": now,
                    "New rate": new["unit_rate"] if new["unit_rate"] is not None else now,
                    "Waste now (%)": float(old.get("waste_pct") or 0.0),
                    "New waste (%)": new["waste_pct"] if new["waste_pct"] is not None else float(old.get("waste_pct") or 0.0),
                    "Margin now (%)": float(old.get("markup_pct") or 0.0),
                    "New margin (%)": new["markup_pct"] if new["markup_pct"] is not None else float(old.get("markup_pct") or 0.0)})
    return out


def save_rates(path: Path | str, rates: Mapping[str, Mapping[str, Any]], *, settings: Mapping[str, Any] | None = None,
               history: tuple[str, str] | None = None, known: Mapping[str, Mapping[str, Any]] | None = None) -> int:
    """Save rates in one company's file, all or none. A blank figure keeps what is saved; a changed rate drops its old labour and
    material split unless a new split comes with it."""
    if known is None:
        from pb_residential_roof_exterior_costing import (
            DEFAULT_EDITABLE_TRADE_RATES_AUD as known,
        )
    now = datetime.now(timezone.utc).isoformat()
    con = _connect(path)
    try:
        with con:
            for key, new in rates.items():
                old = con.execute("SELECT unit_rate, labour_rate, material_rate, subcontract_rate, waste_pct, markup_pct, supplier "
                                  "FROM company_trade_rates WHERE rate_key=?", (key,)).fetchone()
                was = old or (float(known[key]["rate"]), None, None, None, 0.0, 0.0, "")
                rate = round(float(new["unit_rate"]), 2) if new.get("unit_rate") is not None else was[0]
                split = [new.get(c) for c in _SPLIT]
                if all(v is None for v in split) and rate == was[0]:
                    split = list(was[1:4])
                con.execute("INSERT OR REPLACE INTO company_trade_rates(rate_key, unit_rate, labour_rate, material_rate, subcontract_rate, "
                            "waste_pct, markup_pct, supplier, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                            (key, rate, *split, new["waste_pct"] if new.get("waste_pct") is not None else was[4],
                             new["markup_pct"] if new.get("markup_pct") is not None else was[5], new.get("supplier") or was[6], now))
            for name, value in (settings or {}).items():
                con.execute("INSERT OR REPLACE INTO company_pricing_settings(setting_key, setting_value, updated_at) VALUES(?,?,?)",
                            (name, "" if value is None else str(value), now))
            if history:
                con.execute("INSERT INTO supplier_import_history(supplier_name, file_name, rows_imported, imported_at) VALUES(?,?,?,?)",
                            (history[0], history[1], len(rates), now))
    except sqlite3.Error as exc:
        raise ValueError("The rates could not be saved. Nothing was changed.") from exc
    finally:
        con.close()
    return len(rates)


def save_price_list(path: Path | str, read: Mapping[str, Any]) -> int:
    margin = read.get("margin_pct")
    return save_rates(path, read["rates"], settings={} if margin is None else {"margin_pct": round(float(margin), 2)},
                      history=(str(read.get("supplier") or ""), str(read.get("file_name") or "")))


def import_history(path: Path | str) -> list[dict[str, Any]]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT imported_at, file_name, supplier_name, rows_imported FROM supplier_import_history ORDER BY id DESC LIMIT 20")
        return [{"When": str(w)[:16].replace("T", " "), "File": f, "Supplier": s, "Rates": n} for w, f, s, n in rows]
    finally:
        con.close()


def price_list_template(path: Path | str) -> str:
    """The company's current rates as a file to fill in and import again."""
    from pb_residential_roof_exterior_costing import (
        DEFAULT_EDITABLE_TRADE_RATES_AUD as known,
    )

    saved = load_saved_ratebook(db_path=path)
    out = io.StringIO()
    write = csv.writer(out, lineterminator="\n")
    write.writerow(["rate_key", "item", "unit", "rate", "labour", "material", "subcontract", "waste %", "margin %", "supplier"])
    for key, meta in known.items():
        was = saved["lms_splits"].get(key) or {}
        supplier = str(was.get("supplier") or "")
        write.writerow([key, meta["label"], meta["unit"], was.get("unit_rate", meta["rate"]),
                        *("" if was.get(c) is None else was[c] for c in _SPLIT), was.get("waste_pct", 0.0), was.get("markup_pct", 0.0),
                        "'" + supplier if supplier[:1] in tuple("=+-@") else supplier])
    return out.getvalue()
