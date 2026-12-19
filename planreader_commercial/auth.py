"""Multi-tenant Auth, Company Accounts, RBAC & Team Invites (C06–C09)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_ROLES = ("owner", "estimator", "viewer", "client")

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "company.manage",
        "billing.manage",
        "team.invite",
        "ratebook.edit",
        "takeoff.signoff",
        "quote.publish",
        "export.accounting",
        "vr.edit",
        "project.read",
        "audit.read",
    },
    "estimator": {
        "ratebook.edit",
        "takeoff.signoff",
        "quote.publish",
        "export.accounting",
        "vr.edit",
        "project.read",
    },
    "viewer": {
        "project.read",
    },
    "client": {
        "quote.view",
        "quote.accept",
    },
}


def hash_password(password: str, *, salt_hex: str | None = None, iterations: int = 200_000) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique per-user 16-byte salt."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(str(role).lower(), set())


class CommercialAuthStore:
    """SQLite-backed multi-tenant accounts, RBAC, signed sessions, invites & rate limiting."""

    def __init__(self, db_path: Path | str, *, session_secret: str | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._secret = (
            session_secret
            or os.environ.get("PLANREADER_SESSION_SECRET")
            or secrets.token_hex(32)
        ).encode("utf-8")
        self._failed_attempts: dict[str, list[float]] = {}
        self._revoked_tokens: set[str] = set()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    company_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    abn TEXT DEFAULT '',
                    builder_licence TEXT DEFAULT '',
                    logo_url TEXT DEFAULT '',
                    default_gst_pct REAL DEFAULT 10.0,
                    default_margin_pct REAL DEFAULT 20.0,
                    onboarding_complete INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    company_id TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    active INTEGER DEFAULT 1,
                    terms_version_accepted TEXT DEFAULT '',
                    terms_accepted_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (company_id) REFERENCES companies(company_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS team_invites (
                    invite_token TEXT PRIMARY KEY,
                    company_id TEXT NOT NULL,
                    email TEXT NOT NULL,
                    role TEXT NOT NULL,
                    invited_by TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    accepted_at TEXT DEFAULT ''
                )
                """
            )

    def create_company(
        self,
        *,
        name: str,
        abn: str = "",
        builder_licence: str = "",
        logo_url: str = "",
        default_gst_pct: float = 10.0,
        default_margin_pct: float = 20.0,
    ) -> dict[str, Any]:
        company_id = f"co_{secrets.token_hex(8)}"
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO companies
                    (company_id, name, abn, builder_licence, logo_url, default_gst_pct, default_margin_pct, onboarding_complete, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (company_id, name.strip(), abn.strip(), builder_licence.strip(), logo_url.strip(), float(default_gst_pct), float(default_margin_pct), now),
            )
        return self.get_company(company_id)

    def get_company(self, company_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM companies WHERE company_id = ?", (company_id,)).fetchone()
        if not row:
            raise KeyError(f"Unknown company_id: {company_id}")
        return dict(row)

    def complete_onboarding(self, company_id: str, *, abn: str | None = None, builder_licence: str | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            if abn is not None:
                conn.execute("UPDATE companies SET abn = ? WHERE company_id = ?", (abn.strip(), company_id))
            if builder_licence is not None:
                conn.execute("UPDATE companies SET builder_licence = ? WHERE company_id = ?", (builder_licence.strip(), company_id))
            conn.execute("UPDATE companies SET onboarding_complete = 1 WHERE company_id = ?", (company_id,))
        return self.get_company(company_id)

    def create_user(
        self,
        *,
        company_id: str,
        email: str,
        full_name: str,
        password: str,
        role: str = "estimator",
    ) -> dict[str, Any]:
        role_norm = role.strip().lower()
        if role_norm not in VALID_ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of {VALID_ROLES}.")
        user_id = f"usr_{secrets.token_hex(8)}"
        now = datetime.now(timezone.utc).isoformat()
        pw_hash = hash_password(password)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, company_id, email, full_name, role, password_hash, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (user_id, company_id, email.strip().lower(), full_name.strip(), role_norm, pw_hash, now),
            )
        return {
            "user_id": user_id,
            "company_id": company_id,
            "email": email.strip().lower(),
            "full_name": full_name.strip(),
            "role": role_norm,
            "active": True,
        }

    def authenticate(
        self,
        *,
        email: str,
        password: str,
        ttl_seconds: int = 86400,
        max_attempts_per_window: int = 5,
        window_seconds: int = 300,
    ) -> dict[str, Any]:
        key = email.strip().lower()
        now = time.time()
        attempts = [t for t in self._failed_attempts.get(key, []) if now - t < window_seconds]
        self._failed_attempts[key] = attempts
        if len(attempts) >= max_attempts_per_window:
            raise PermissionError("Too many failed login attempts. Please wait before retrying.")

        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ? AND active = 1", (key,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            self._failed_attempts[key].append(now)
            raise PermissionError("Invalid email or password.")

        self._failed_attempts.pop(key, None)
        token = self.issue_session_token(
            user_id=row["user_id"],
            company_id=row["company_id"],
            role=row["role"],
            ttl_seconds=ttl_seconds,
        )
        return {
            "token": token,
            "user_id": row["user_id"],
            "company_id": row["company_id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
        }

    def issue_session_token(self, *, user_id: str, company_id: str, role: str, ttl_seconds: int = 86400) -> str:
        payload = {
            "uid": user_id,
            "cid": company_id,
            "role": role,
            "exp": int(time.time()) + max(60, int(ttl_seconds)),
            "jti": secrets.token_hex(8),
        }
        body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")).decode("ascii")
        sig = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def verify_session_token(self, token: str) -> dict[str, Any]:
        if not token or "." not in token:
            raise PermissionError("Malformed session token.")
        if token in self._revoked_tokens:
            raise PermissionError("Session token has been revoked.")
        body, sig = token.rsplit(".", 1)
        expected = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise PermissionError("Invalid session signature.")
        payload = json.loads(base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise PermissionError("Session token expired.")
        return payload

    def revoke_session_token(self, token: str) -> None:
        self._revoked_tokens.add(token)

    def require_permission(self, token: str, permission: str, *, target_company_id: str | None = None) -> dict[str, Any]:
        claims = self.verify_session_token(token)
        if target_company_id and claims["cid"] != target_company_id:
            raise PermissionError("Cross-tenant access denied.")
        if not has_permission(claims["role"], permission):
            raise PermissionError(f"Role '{claims['role']}' lacks permission '{permission}'.")
        return claims

    def create_invite(
        self,
        *,
        company_id: str,
        email: str,
        role: str,
        invited_by: str,
        ttl_hours: int = 72,
    ) -> dict[str, Any]:
        role_norm = role.strip().lower()
        if role_norm not in VALID_ROLES:
            raise ValueError(f"Invalid invite role '{role}'.")
        token = f"inv_{secrets.token_urlsafe(24)}"
        expires_at = time.time() + max(1, int(ttl_hours)) * 3600
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO team_invites (invite_token, company_id, email, role, invited_by, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (token, company_id, email.strip().lower(), role_norm, invited_by, expires_at),
            )
        return {"invite_token": token, "company_id": company_id, "email": email.strip().lower(), "role": role_norm, "expires_at": expires_at}

    def accept_invite(self, *, invite_token: str, full_name: str, password: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM team_invites WHERE invite_token = ?", (invite_token,)).fetchone()
            if not row:
                raise PermissionError("Invalid invite token.")
            if row["accepted_at"]:
                raise PermissionError("Invite has already been used.")
            if float(row["expires_at"]) < time.time():
                raise PermissionError("Invite token has expired.")
        user = self.create_user(
            company_id=row["company_id"],
            email=row["email"],
            full_name=full_name,
            password=password,
            role=row["role"],
        )
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("UPDATE team_invites SET accepted_at = ? WHERE invite_token = ?", (now, invite_token))
        return user

    def accept_legal_terms(self, *, user_id: str, terms_version: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET terms_version_accepted = ?, terms_accepted_at = ? WHERE user_id = ?",
                (terms_version.strip(), now, user_id),
            )
        return {"user_id": user_id, "terms_version": terms_version.strip(), "accepted_at": now}

    def has_accepted_terms(self, user_id: str, required_version: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT terms_version_accepted FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return bool(row and row["terms_version_accepted"] == required_version)
