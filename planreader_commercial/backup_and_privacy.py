"""Verified Workspace Backup/Restore & AU Privacy Act / GDPR Tenant Export & Purge (C26–C27)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_verified_backup_archive(source_dir: Path | str, output_zip: Path | str) -> dict[str, Any]:
    """Create a portable ZIP backup with a SHA-256 manifest for every file (C26)."""
    src = Path(source_dir)
    out = Path(output_zip)
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, str] = {}
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in sorted(src.rglob("*")):
            if not fpath.is_file():
                continue
            rel = fpath.relative_to(src).as_posix()
            raw = fpath.read_bytes()
            manifest[rel] = _sha256_bytes(raw)
            zf.writestr(rel, raw)
        meta = {
            "schema": "planreader-backup-v1",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "file_count": len(manifest),
            "files": manifest,
        }
        zf.writestr("BACKUP_MANIFEST.json", json.dumps(meta, indent=2, sort_keys=True))
    return meta


def restore_verified_backup_archive(archive_zip: Path | str, target_dir: Path | str) -> dict[str, Any]:
    """Verify SHA-256 checksums for every file in a backup archive before restoring (C26)."""
    arch = Path(archive_zip)
    dst = Path(target_dir)
    dst.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(arch, "r") as zf:
        meta = json.loads(zf.read("BACKUP_MANIFEST.json").decode("utf-8"))
        files: dict[str, str] = meta.get("files") or {}
        for rel, expected_sha in files.items():
            # Prevent path traversal (Zip Slip)
            dest_path = (dst / rel).resolve()
            if not str(dest_path).startswith(str(dst.resolve())):
                raise ValueError(f"Unsafe archive path detected: {rel}")
            raw = zf.read(rel)
            actual_sha = _sha256_bytes(raw)
            if actual_sha != expected_sha:
                raise ValueError(f"Checksum mismatch for {rel}: expected {expected_sha}, got {actual_sha}")
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(raw)
    return {"restored": True, "file_count": len(files), "target_dir": str(dst)}


def export_tenant_privacy_bundle(db_path: Path | str, company_id: str) -> dict[str, Any]:
    """Export all data held for a tenant under Australian Privacy Principles (APP) / GDPR (C27)."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    bundle: dict[str, Any] = {
        "schema": "planreader-privacy-export-v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "company_id": company_id,
        "tables": {},
    }
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for table in tables:
            cols = [c[1] for c in conn.execute(f"PRAGMA table_info({table})").fetchall()]
            if "company_id" not in cols:
                continue
            rows = conn.execute(f"SELECT * FROM {table} WHERE company_id = ?", (company_id,)).fetchall()
            cleaned = []
            for r in rows:
                d = dict(r)
                if "password_hash" in d:
                    d["password_hash"] = "[REDACTED]"
                cleaned.append(d)
            bundle["tables"][table] = cleaned
    finally:
        conn.close()
    return bundle


def purge_tenant_data(db_path: Path | str, company_id: str) -> dict[str, int]:
    """Securely purge all tenant rows across commercial tables (excluding immutable audit hashes unless requested) (C27)."""
    conn = sqlite3.connect(db_path)
    deleted: dict[str, int] = {}
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for table in ("team_invites", "usage_meter", "subscriptions", "users", "companies"):
            if table in tables:
                cur = conn.execute(f"DELETE FROM {table} WHERE company_id = ?", (company_id,))
                deleted[table] = int(cur.rowcount)
        conn.commit()
    finally:
        conn.close()
    return deleted
