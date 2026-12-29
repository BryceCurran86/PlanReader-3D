"""Commercial Plans, Entitlements, Stripe Webhook Verification, Usage Metering & Legal Gate (C11–C15)."""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_LEGAL_TERMS_VERSION = "2026-12-AU-v1"

# The same four plans as JobHub's jobhub/plans.py. Prices are a month, before GST. 0 is no limit.
PLAN_TIERS: dict[str, dict[str, Any]] = {
    "trade": {
        "code": "trade",
        "name": "Trade",
        "monthly_aud": 299.00,
        "max_seats": 1,
        "max_employees": 8,
        "monthly_plan_analyses": 5,
        "one_trade_only": True,
        "vr_editor_enabled": False,
        "accounting_exports_enabled": True,
        "client_portal_enabled": True,
        "api_access_enabled": False,
    },
    "pro": {
        "code": "pro",
        "name": "Pro",
        "monthly_aud": 599.00,
        "max_seats": 4,
        "max_employees": 20,
        "monthly_plan_analyses": 15,
        "one_trade_only": False,
        "vr_editor_enabled": True,
        "accounting_exports_enabled": True,
        "client_portal_enabled": True,
        "api_access_enabled": False,
    },
    "business": {
        "code": "business",
        "name": "Business",
        "monthly_aud": 999.00,
        "max_seats": 20,
        "max_employees": 100,
        "monthly_plan_analyses": 50,
        "one_trade_only": False,
        "vr_editor_enabled": True,
        "accounting_exports_enabled": True,
        "client_portal_enabled": True,
        "api_access_enabled": True,
    },
    "unlimited": {
        "code": "unlimited",
        "name": "Unlimited",
        "monthly_aud": 1499.00,
        "max_seats": 0,
        "max_employees": 0,
        "monthly_plan_analyses": 0,
        "one_trade_only": False,
        "vr_editor_enabled": True,
        "accounting_exports_enabled": True,
        "client_portal_enabled": True,
        "api_access_enabled": True,
    },
}
TRIAL_PLANS_PER_MONTH = 3
_OLD_CODES = {"starter": "trade", "builder_pro": "pro", "enterprise": "business"}


def plan_tier(code: str) -> dict[str, Any] | None:
    """The plan with this code. The three plans sold before these four are read as the nearest of them."""
    tier = PLAN_TIERS.get(_OLD_CODES.get(code, code))
    return dict(tier) if tier else None


def next_plan(code: str) -> dict[str, Any] | None:
    order = list(PLAN_TIERS)
    return PLAN_TIERS[order[order.index(code) + 1]] if code in order[:-1] else None


def verify_stripe_webhook_signature(
    payload_bytes: bytes,
    signature_header: str,
    webhook_secret: str,
    *,
    tolerance_seconds: int = 300,
    now_ts: int | None = None,
) -> bool:
    """Verify a Stripe-Signature header (t=...,v1=...) using constant-time HMAC-SHA256."""
    if not signature_header or not webhook_secret:
        return False
    parts: dict[str, list[str]] = {}
    for item in signature_header.split(","):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        parts.setdefault(k.strip(), []).append(v.strip())
    ts_list = parts.get("t") or []
    sigs = parts.get("v1") or []
    if not ts_list or not sigs:
        return False
    try:
        ts = int(ts_list[0])
    except ValueError:
        return False
    current = int(time.time()) if now_ts is None else int(now_ts)
    if abs(current - ts) > tolerance_seconds:
        return False
    signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
    expected = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


def build_stripe_signature_header(payload_bytes: bytes, webhook_secret: str, *, ts: int | None = None) -> str:
    """Helper for generating valid Stripe-Signature headers in tests and sandbox mode."""
    stamp = int(time.time()) if ts is None else int(ts)
    signed_payload = f"{stamp}.".encode("utf-8") + payload_bytes
    sig = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={sig}"


class CommercialBillingStore:
    """SQLite-backed subscription state, Stripe webhook idempotency & monthly usage metering."""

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
                CREATE TABLE IF NOT EXISTS subscriptions (
                    company_id TEXT PRIMARY KEY,
                    plan_code TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stripe_customer_id TEXT DEFAULT '',
                    stripe_subscription_id TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS webhook_events (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    processed_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS usage_meter (
                    company_id TEXT NOT NULL,
                    billing_month TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (company_id, billing_month, metric)
                )
                """
            )

    def set_subscription(
        self,
        *,
        company_id: str,
        plan_code: str,
        status: str = "active",
        stripe_customer_id: str = "",
        stripe_subscription_id: str = "",
    ) -> dict[str, Any]:
        tier = plan_tier(plan_code)
        if tier is None:
            raise ValueError(f"Unknown plan_code '{plan_code}'")
        plan_code = tier["code"]
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO subscriptions (company_id, plan_code, status, stripe_customer_id, stripe_subscription_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(company_id) DO UPDATE SET
                    plan_code=excluded.plan_code,
                    status=excluded.status,
                    stripe_customer_id=excluded.stripe_customer_id,
                    stripe_subscription_id=excluded.stripe_subscription_id,
                    updated_at=excluded.updated_at
                """,
                (company_id, plan_code, status, stripe_customer_id, stripe_subscription_id, now),
            )
        return self.get_entitlements(company_id)

    def get_entitlements(self, company_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM subscriptions WHERE company_id = ?", (company_id,)).fetchone()
        if not row:
            return {"company_id": company_id, "status": "trialing", **PLAN_TIERS["pro"], "monthly_plan_analyses": TRIAL_PLANS_PER_MONTH}
        tier = plan_tier(row["plan_code"]) or dict(PLAN_TIERS["trade"])
        active = row["status"] in ("active", "trialing")
        if not active:
            tier["vr_editor_enabled"] = False
            tier["accounting_exports_enabled"] = False
        return {
            "company_id": company_id,
            "status": row["status"],
            "stripe_customer_id": row["stripe_customer_id"],
            "stripe_subscription_id": row["stripe_subscription_id"],
            **tier,
        }

    def process_stripe_webhook(
        self,
        *,
        payload_bytes: bytes,
        signature_header: str,
        webhook_secret: str,
    ) -> dict[str, Any]:
        if not verify_stripe_webhook_signature(payload_bytes, signature_header, webhook_secret):
            raise PermissionError("Invalid Stripe webhook signature.")
        event = json.loads(payload_bytes.decode("utf-8"))
        event_id = str(event.get("id") or "")
        event_type = str(event.get("type") or "")
        if not event_id or not event_type:
            raise ValueError("Malformed Stripe event payload.")

        with self._connect() as conn:
            seen = conn.execute("SELECT 1 FROM webhook_events WHERE event_id = ?", (event_id,)).fetchone()
            if seen:
                return {"duplicate": True, "event_id": event_id, "event_type": event_type}

        obj = (event.get("data") or {}).get("object") or {}
        metadata = obj.get("metadata") or {}
        company_id = str(metadata.get("company_id") or "")
        paid = plan_tier(str(metadata.get("plan_code") or ""))
        # a renewal need not name the plan: the company stays on the one it has
        plan_code = paid["code"] if paid else self.get_entitlements(company_id)["code"]

        entitlements = None
        if event_type in ("checkout.session.completed", "invoice.paid") and company_id:
            entitlements = self.set_subscription(
                company_id=company_id,
                plan_code=plan_code,
                status="active",
                stripe_customer_id=str(obj.get("customer") or ""),
                stripe_subscription_id=str(obj.get("subscription") or obj.get("id") or ""),
            )
        elif event_type == "customer.subscription.deleted" and company_id:
            entitlements = self.set_subscription(
                company_id=company_id,
                plan_code=plan_code,
                status="canceled",
                stripe_customer_id=str(obj.get("customer") or ""),
                stripe_subscription_id=str(obj.get("id") or ""),
            )

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO webhook_events (event_id, event_type, processed_at) VALUES (?, ?, ?)",
                (event_id, event_type, now),
            )
        return {"duplicate": False, "event_id": event_id, "event_type": event_type, "entitlements": entitlements}

    @staticmethod
    def _current_month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def record_usage(self, company_id: str, metric: str, amount: int = 1, *, billing_month: str | None = None) -> int:
        month = billing_month or self._current_month()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_meter (company_id, billing_month, metric, quantity)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(company_id, billing_month, metric)
                DO UPDATE SET quantity = quantity + excluded.quantity
                """,
                (company_id, month, metric, int(amount)),
            )
            row = conn.execute(
                "SELECT quantity FROM usage_meter WHERE company_id = ? AND billing_month = ? AND metric = ?",
                (company_id, month, metric),
            ).fetchone()
        return int(row["quantity"])

    def get_usage(self, company_id: str, *, billing_month: str | None = None) -> dict[str, int]:
        month = billing_month or self._current_month()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT metric, quantity FROM usage_meter WHERE company_id = ? AND billing_month = ?",
                (company_id, month),
            ).fetchall()
        return {r["metric"]: int(r["quantity"]) for r in rows}

    def check_plan_analysis_quota(self, company_id: str, *, billing_month: str | None = None) -> dict[str, Any]:
        ent = self.get_entitlements(company_id)
        usage = self.get_usage(company_id, billing_month=billing_month)
        used = usage.get("plan_analyses", 0)
        limit = int(ent["monthly_plan_analyses"])
        open_account = ent["status"] in ("active", "trialing")
        return {
            "allowed": open_account and (not limit or used < limit),
            "plan_code": ent["code"],
            "used": used,
            "limit": limit,
            "remaining": (max(0, limit - used) if limit else None) if open_account else 0,
            "upgrade_required": not open_account or bool(limit and used >= limit),
        }
