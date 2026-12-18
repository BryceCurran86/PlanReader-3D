"""Startup environment, storage, dependency & brand-hygiene preflight validator (C04)."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sqlite3
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PreflightCheck:
    name: str
    status: str  # "ok" | "warn" | "fail"
    detail: str


def _check_module(module_name: str, label: str, required: bool = True) -> PreflightCheck:
    found = importlib.util.find_spec(module_name) is not None
    if found:
        return PreflightCheck(label, "ok", f"Python module '{module_name}' available")
    return PreflightCheck(
        label,
        "fail" if required else "warn",
        f"Python module '{module_name}' is not installed",
    )


def _check_writable_dir(path: Path, label: str) -> PreflightCheck:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".preflight_{os.getpid()}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return PreflightCheck(label, "ok", f"Writable directory: {path}")
    except Exception as exc:
        return PreflightCheck(label, "fail", f"Cannot write to {path}: {exc}")


def run_preflight_checks(
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
    require_production_secrets: bool = False,
) -> dict[str, Any]:
    """Run startup readiness checks for commercial deployment."""
    root = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
    storage = Path(data_dir) if data_dir else Path(os.environ.get("PLANREADER_DATA_DIR", root / "planreader_data"))
    env_mode = os.environ.get("PLANREADER_ENV", "development").lower()
    prod_strict = require_production_secrets or env_mode == "production"

    checks: list[PreflightCheck] = [
        _check_writable_dir(storage, "data_directory"),
        _check_module("fitz", "pymupdf_pdf_engine", required=True),
        _check_module("shapely", "shapely_geometry_engine", required=True),
        _check_module("PIL", "pillow_imaging", required=True),
        _check_module("streamlit", "streamlit_ui", required=False),
        _check_module("openpyxl", "excel_boq_export", required=False),
    ]

    # SQLite self-test
    try:
        with tempfile.TemporaryDirectory() as td:
            conn = sqlite3.connect(Path(td) / "probe.db")
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
            conn.execute("INSERT INTO t VALUES (1)")
            conn.commit()
            conn.close()
        checks.append(PreflightCheck("sqlite_storage", "ok", f"SQLite {sqlite3.sqlite_version} operational"))
    except Exception as exc:
        checks.append(PreflightCheck("sqlite_storage", "fail", f"SQLite error: {exc}"))

    # VR Studio dist bundle check
    vr_index = root / "vr-editor" / "dist" / "index.html"
    if vr_index.exists():
        checks.append(PreflightCheck("vr_studio_bundle", "ok", f"Built VR Studio bundle present at {vr_index}"))
    else:
        checks.append(PreflightCheck("vr_studio_bundle", "warn", f"VR Studio dist bundle missing at {vr_index}"))

    # Tesseract OCR binary (optional for vector PDFs, required for raster plans)
    tess = shutil.which("tesseract")
    checks.append(
        PreflightCheck(
            "tesseract_ocr",
            "ok" if tess else "warn",
            f"tesseract found at {tess}" if tess else "tesseract binary not on PATH (raster OCR limited)",
        )
    )

    # Secret hygiene in production
    session_secret = os.environ.get("PLANREADER_SESSION_SECRET", "")
    if len(session_secret) >= 32:
        checks.append(PreflightCheck("session_secret", "ok", "PLANREADER_SESSION_SECRET configured (>=32 chars)"))
    else:
        checks.append(
            PreflightCheck(
                "session_secret",
                "fail" if prod_strict else "warn",
                "PLANREADER_SESSION_SECRET missing or shorter than 32 chars",
            )
        )

    # Brand hygiene check on render.yaml
    render_yaml = root / "render.yaml"
    if render_yaml.exists():
        text = render_yaml.read_text(encoding="utf-8", errors="ignore").lower()
        bad_brand = "premier-brushworks" in text or "premier brushworks" in text
        checks.append(
            PreflightCheck(
                "brand_hygiene_render_yaml",
                "fail" if bad_brand else "ok",
                "Prohibited legacy brand found in render.yaml" if bad_brand else "render.yaml brand-clean",
            )
        )

    failed = [c for c in checks if c.status == "fail"]
    warned = [c for c in checks if c.status == "warn"]
    return {
        "ready": len(failed) == 0,
        "environment": env_mode,
        "failed_count": len(failed),
        "warn_count": len(warned),
        "ok_count": sum(1 for c in checks if c.status == "ok"),
        "checks": [asdict(c) for c in checks],
    }
