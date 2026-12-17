"""SQLite Online Backup, Integrity Verification, Restore & Portable Project Archive (T78).

Provides safe timestamped online SQLite backups via ``sqlite3.Connection.backup()``,
PRAGMA integrity checks, verified restore, and portable ZIP project archives bundling
jobs, company ratebook, estimator sign-offs, BOQs, and VR scenes.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from typing import Any, Optional, Sequence
import zipfile

BACKUP_ARCHIVE_SCHEMA_VERSION = "1.0.0"
DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "planreader_data"
DEFAULT_BACKUPS_DIR = DEFAULT_DATA_DIR / "backups"


def backup_sqlite_database(
    src_db_path: Path | str,
    *,
    backup_dir: Path | str = DEFAULT_BACKUPS_DIR,
    label: str = "",
) -> dict[str, Any]:
    """Perform a safe online SQLite backup and verify PRAGMA integrity_check == 'ok'."""
    src = Path(src_db_path)
    if not src.is_file():
        raise FileNotFoundError(f"SQLite database not found: {src}")
    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tag = f"_{label}" if label else ""
    dest = bdir / f"{src.stem}_{stamp}{tag}.db"

    with sqlite3.connect(str(src)) as src_con, sqlite3.connect(str(dest)) as dst_con:
        src_con.backup(dst_con)

    # Verify backup integrity
    with sqlite3.connect(str(dest)) as chk_con:
        integrity = chk_con.execute("PRAGMA integrity_check").fetchone()
    ok = bool(integrity and str(integrity[0]).lower() == "ok")
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    return {
        "schema_version": BACKUP_ARCHIVE_SCHEMA_VERSION,
        "source_db": str(src),
        "backup_path": str(dest),
        "bytes": dest.stat().st_size,
        "sha256": sha,
        "integrity_ok": ok,
        "created_at": stamp,
    }


def restore_sqlite_database(
    backup_db_path: Path | str,
    target_db_path: Path | str,
) -> dict[str, Any]:
    """Verify backup integrity and safely restore it to target_db_path via sqlite3.backup()."""
    bak = Path(backup_db_path)
    if not bak.is_file():
        raise FileNotFoundError(f"Backup file not found: {bak}")
    with sqlite3.connect(str(bak)) as chk_con:
        integrity = chk_con.execute("PRAGMA integrity_check").fetchone()
    if not integrity or str(integrity[0]).lower() != "ok":
        raise ValueError("backup_sqlite_integrity_check_failed")

    dst = Path(target_db_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(bak)) as src_con, sqlite3.connect(str(dst)) as dst_con:
        src_con.backup(dst_con)
    return {
        "schema_version": BACKUP_ARCHIVE_SCHEMA_VERSION,
        "restored_from": str(bak),
        "target_db": str(dst),
        "integrity_ok": True,
    }


def export_portable_project_archive(
    archive_zip_path: Path | str,
    *,
    files_to_bundle: Sequence[Path | str],
    project_meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Bundle ratebook, job DB, BOQs, quotes, and VR scenes into one portable verified .zip archive."""
    out = Path(archive_zip_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest_entries: list[dict[str, Any]] = []

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in files_to_bundle:
            p = Path(item)
            if not p.is_file():
                continue
            raw = p.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            arcname = p.name
            zf.writestr(arcname, raw)
            manifest_entries.append({"file_name": arcname, "bytes": len(raw), "sha256": sha})
        manifest = {
            "schema_version": BACKUP_ARCHIVE_SCHEMA_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "project_meta": dict(project_meta or {}),
            "files": manifest_entries,
        }
        zf.writestr("archive_manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))

    return {
        "schema_version": BACKUP_ARCHIVE_SCHEMA_VERSION,
        "archive_path": str(out),
        "bundled_file_count": len(manifest_entries),
        "archive_bytes": out.stat().st_size,
        "files": manifest_entries,
    }


def verify_and_extract_project_archive(
    archive_zip_path: Path | str,
    extract_dir: Path | str,
) -> dict[str, Any]:
    """Safely verify SHA-256 checksums and extract a portable project archive (rejecting path traversal)."""
    src = Path(archive_zip_path)
    dest = Path(extract_dir)
    dest.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []

    with zipfile.ZipFile(src, "r") as zf:
        manifest = json.loads(zf.read("archive_manifest.json").decode("utf-8"))
        expected = {f["file_name"]: f["sha256"] for f in manifest.get("files") or ()}
        for name, exp_sha in expected.items():
            if "/" in name or "\\" in name or ".." in name:
                raise ValueError(f"unsafe_archive_member_path: {name}")
            raw = zf.read(name)
            actual_sha = hashlib.sha256(raw).hexdigest()
            if actual_sha != exp_sha:
                raise ValueError(f"archive_checksum_mismatch: {name}")
            (dest / name).write_bytes(raw)
            extracted.append(name)

    return {
        "schema_version": BACKUP_ARCHIVE_SCHEMA_VERSION,
        "verified_and_extracted_count": len(extracted),
        "extracted_files": extracted,
        "project_meta": manifest.get("project_meta") or {},
    }
