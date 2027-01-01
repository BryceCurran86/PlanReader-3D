"""Authenticated scope for ordered review persistence. No unscoped production writes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Mapping
from pb_data_dir import planreader_data_dir

_ALLOWED = {"admin", "developer", "estimator", "senior estimator"}


def review_scope(user: Mapping, *, configured_company=None):
    """Validate and return ``(company_id, principal_id, username)`` or ``None`` if unauthorized."""
    company = str(user.get("company_id") or configured_company or "").strip()
    username = str(user.get("username") or "").strip()
    principal = str(user.get("id") or username).strip()
    # Open local demo session is not a verified login.
    if (
        not company
        or not username
        or not principal
        or username == "local"
        or str(user.get("role") or "").lower() not in _ALLOWED
    ):
        return None
    return company, principal, username


def scoped_ratebook_path(scope, *, base=None):
    """Return an isolated SQLite ratebook path bound strictly to ``(company_id, principal_id)``."""
    if not scope:
        raise PermissionError("Authenticated company and estimator scope required")
    company, principal, _ = scope
    root = Path(base) if base is not None else planreader_data_dir() / "ordered_scoped_ratebooks"
    digest = hashlib.sha256(json.dumps([company, principal], separators=(",", ":")).encode()).hexdigest()
    root.mkdir(parents=True, exist_ok=True)
    path = root / (digest + ".db")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS scope_owner "
            "(id INTEGER PRIMARY KEY CHECK(id=1), company_id TEXT NOT NULL, principal_id TEXT NOT NULL)"
        )
        conn.execute("INSERT OR IGNORE INTO scope_owner VALUES (1, ?, ?)", (company, principal))
        if conn.execute("SELECT company_id, principal_id FROM scope_owner WHERE id=1").fetchone() != (company, principal):
            raise PermissionError("Ratebook scope mismatch")
    return path


def review_fingerprint(*, document_id, workspace_id, page_index, source_sha, wall_sha, costing):
    """Bind estimator acknowledgement to exact document, workspace, geometry SHAs, and costing payload."""
    for digest in (source_sha, wall_sha):
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest.lower()):
            raise ValueError("Review requires valid SHA-256 source and wall evidence")
    return hashlib.sha256(
        json.dumps(
            [workspace_id, document_id, page_index, source_sha, wall_sha, costing],
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()
