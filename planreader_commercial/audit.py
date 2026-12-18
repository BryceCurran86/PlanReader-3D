"""Tamper-evident hash-chained commercial audit trail (C10)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class CommercialAuditLog:
    """Append-only SHA-256 hash-chained audit ledger per tenant."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS commercial_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_utc TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_company ON commercial_audit_log (company_id, id)"
            )

    @staticmethod
    def _compute_hash(
        ts_utc: str,
        company_id: str,
        actor_user_id: str,
        action: str,
        resource_type: str,
        resource_id: str,
        payload_json: str,
        prev_hash: str,
    ) -> str:
        raw = "|".join(
            [ts_utc, company_id, actor_user_id, action, resource_type, resource_id, payload_json, prev_hash]
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def record(
        self,
        *,
        company_id: str,
        actor_user_id: str,
        action: str,
        resource_type: str,
        resource_id: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts_utc = datetime.now(timezone.utc).isoformat()
        payload_json = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"))
        with self._connect() as conn:
            row = conn.execute(
                "SELECT entry_hash FROM commercial_audit_log WHERE company_id = ? ORDER BY id DESC LIMIT 1",
                (company_id,),
            ).fetchone()
            prev_hash = row["entry_hash"] if row else "0" * 64
            entry_hash = self._compute_hash(
                ts_utc, company_id, actor_user_id, action, resource_type, resource_id, payload_json, prev_hash
            )
            cur = conn.execute(
                """
                INSERT INTO commercial_audit_log
                    (ts_utc, company_id, actor_user_id, action, resource_type, resource_id, payload_json, prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts_utc, company_id, actor_user_id, action, resource_type, resource_id, payload_json, prev_hash, entry_hash),
            )
            return {
                "id": cur.lastrowid,
                "ts_utc": ts_utc,
                "company_id": company_id,
                "actor_user_id": actor_user_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "payload": payload or {},
                "prev_hash": prev_hash,
                "entry_hash": entry_hash,
            }

    def list_entries(self, company_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM commercial_audit_log WHERE company_id = ? ORDER BY id ASC LIMIT ?",
                (company_id, max(1, int(limit))),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json"))
            out.append(d)
        return out

    def verify_chain(self, company_id: str) -> dict[str, Any]:
        """Verify no audit row has been altered or deleted for this company."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM commercial_audit_log WHERE company_id = ? ORDER BY id ASC",
                (company_id,),
            ).fetchall()
        expected_prev = "0" * 64
        for idx, r in enumerate(rows):
            if r["prev_hash"] != expected_prev:
                return {"valid": False, "checked": idx + 1, "broken_id": r["id"], "reason": "prev_hash_mismatch"}
            recomputed = self._compute_hash(
                r["ts_utc"],
                r["company_id"],
                r["actor_user_id"],
                r["action"],
                r["resource_type"],
                r["resource_id"],
                r["payload_json"],
                r["prev_hash"],
            )
            if recomputed != r["entry_hash"]:
                return {"valid": False, "checked": idx + 1, "broken_id": r["id"], "reason": "entry_hash_mismatch"}
            expected_prev = r["entry_hash"]
        return {"valid": True, "checked": len(rows), "broken_id": None, "reason": "ok"}
