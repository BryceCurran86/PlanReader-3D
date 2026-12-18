"""Schema Migrations, Backup Retention Pruner, Support Diagnostic Bundle & Quote Reminders (C51–C54)."""
from __future__ import annotations

import json
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .preflight import run_preflight_checks
from .telemetry import StructuredTelemetry, redact_pii


MIGRATIONS: list[tuple[str, str]] = [
    (
        "001_commercial_core",
        """
        CREATE TABLE IF NOT EXISTS commercial_quotes (
            quote_number TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            project_name TEXT NOT NULL,
            client_name TEXT NOT NULL,
            total_inc_gst_cents INTEGER NOT NULL,
            valid_until TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'sent',
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        "002_variation_orders",
        """
        CREATE TABLE IF NOT EXISTS commercial_variation_orders (
            variation_number TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            quote_number TEXT NOT NULL,
            delta_inc_gst_cents INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_client_approval',
            created_at TEXT NOT NULL
        );
        """,
    ),
]


def run_commercial_migrations(db_path: Path | str) -> dict[str, Any]:
    """Idempotently apply versioned commercial DB migrations with tracking table (C51)."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    applied: list[str] = []
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        existing = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        for version, sql in MIGRATIONS:
            if version in existing:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, datetime.now(timezone.utc).isoformat()),
            )
            applied.append(version)
        total = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    return {"newly_applied": applied, "applied_versions": total}


def prune_backup_archives(backup_dir: Path | str, *, keep_latest: int = 7) -> dict[str, Any]:
    """Keep the newest N verified backup ZIPs and prune older archives safely (C52)."""
    bdir = Path(backup_dir)
    if not bdir.is_dir():
        return {"kept": [], "pruned": []}
    zips = sorted(bdir.glob("*.zip"), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    keep_n = max(1, int(keep_latest))
    kept = zips[:keep_n]
    pruned = zips[keep_n:]
    for old in pruned:
        old.unlink(missing_ok=True)
    return {"kept": [p.name for p in kept], "pruned": [p.name for p in pruned]}


def export_redacted_support_bundle(
    *,
    data_dir: Path | str,
    output_zip: Path | str,
    telemetry: StructuredTelemetry | None = None,
) -> dict[str, Any]:
    """Export a PII-redacted, secret-free diagnostic ZIP for customer support (C53)."""
    out = Path(output_zip)
    out.parent.mkdir(parents=True, exist_ok=True)
    pf = run_preflight_checks(data_dir=Path(data_dir))
    events_ndjson = telemetry.to_ndjson(limit=200) if telemetry else ""
    summary = {
        "schema": "planreader-support-bundle-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "preflight": redact_pii(pf),
    }
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("preflight.json", json.dumps(summary, indent=2, sort_keys=True))
        zf.writestr("telemetry.ndjson", events_ndjson)
    return {"bundle_path": str(out), "preflight_ready": pf["ready"]}


def evaluate_quote_followups(
    quotes: list[dict[str, Any]],
    *,
    now_utc: datetime | None = None,
    warn_within_days: int = 5,
) -> dict[str, list[dict[str, Any]]]:
    """Classify sent quotes into expiring_soon, expired, and active for builder follow-up (C54)."""
    now = now_utc or datetime.now(timezone.utc)
    expiring_soon: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for q in quotes:
        status = str(q.get("status") or "sent").lower()
        if status in ("accepted", "declined"):
            continue
        raw_valid = str(q.get("valid_until") or "")
        try:
            vu = datetime.fromisoformat(raw_valid.replace("Z", "+00:00"))
            if vu.tzinfo is None:
                vu = vu.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        days_left = (vu - now).total_seconds() / 86400.0
        entry = {
            "quote_number": q.get("quote_number"),
            "client_name": q.get("client_name"),
            "days_remaining": round(days_left, 1),
        }
        if days_left < 0:
            expired.append(entry)
        elif days_left <= warn_within_days:
            expiring_soon.append(entry)
        else:
            active.append(entry)
    return {"expiring_soon": expiring_soon, "expired": expired, "active": active}
