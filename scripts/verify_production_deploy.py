"""One-Click Production Cloud Deploy Smoke-Test Verifier (Item 5).

Usage:
    python scripts/verify_production_deploy.py http://127.0.0.1:8765
    python scripts/verify_production_deploy.py https://planreader-vr-studio.onrender.com
"""
from __future__ import annotations

import gzip
import json
import sys
import urllib.error
import urllib.request
from typing import Any


def verify_deploy(base_url: str, *, timeout: float = 10.0) -> dict[str, Any]:
    base = base_url.rstrip("/")
    results: list[dict[str, Any]] = []

    def check(name: str, fn) -> None:
        try:
            detail = fn()
            results.append({"check": name, "status": "ok", "detail": detail})
        except Exception as exc:
            results.append({"check": name, "status": "fail", "detail": str(exc)})

    def _get(path: str, headers: dict[str, str] | None = None):
        req = urllib.request.Request(f"{base}{path}", headers=headers or {})
        return urllib.request.urlopen(req, timeout=timeout)

    def _check_health() -> str:
        with _get("/api/health") as r:
            assert r.status == 200
            assert r.headers.get("X-Content-Type-Options") == "nosniff"
            assert r.headers.get("X-Frame-Options") == "SAMEORIGIN"
            d = json.loads(r.read())
            assert d["status"] == "ok"
            return f"dist_ready={d.get('dist_ready')} workspaces={d.get('workspaces_count')}"

    def _check_commercial_status() -> str:
        with _get("/api/commercial/status") as r:
            d = json.loads(r.read())
            assert d["status"] == "ok"
            assert d["database"]["ok"] is True
            return f"db={d['database']['backend']} email={d.get('email_provider')} preflight={d.get('preflight_ok')}"

    def _check_pages() -> str:
        for p, needle in [
            ("/", "PlanReader"),
            ("/onboarding", "Welcome to PlanReader 3D"),
            ("/pricing", "Builder ROI"),
            ("/dashboard", "Builder Pipeline Dashboard"),
        ]:
            with _get(p) as r:
                body = r.read().decode("utf-8", "ignore")
                assert r.status == 200 and needle in body, f"{p} missing '{needle}'"
        return "All 4 pages (/, /onboarding, /pricing, /dashboard) HTTP 200"

    def _check_gzip_and_workspaces() -> str:
        with _get("/api/workspaces", headers={"Accept-Encoding": "gzip"}) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            ws = json.loads(raw).get("workspaces") or []
            if ws:
                with _get(f"/api/editor/workspaces/{ws[0]}/manifest", headers={"Accept-Encoding": "gzip"}) as mr:
                    assert mr.headers.get("Content-Encoding") == "gzip", "Manifest not gzipped"
                    gz_len = len(mr.read())
                    return f"{len(ws)} workspaces; gzip manifest={gz_len}B"
            return "0 workspaces (blank host ok)"

    def _check_stripe_webhook_rejects_bad_sig() -> str:
        req = urllib.request.Request(
            f"{base}/api/commercial/billing/stripe-webhook",
            data=b'{"id":"evt_bad","type":"invoice.paid"}',
            headers={"Content-Type": "application/json", "Stripe-Signature": "t=1,v1=invalid"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=timeout)
            raise AssertionError("Bad Stripe signature was unexpectedly accepted")
        except urllib.error.HTTPError as err:
            assert err.code == 403, f"Expected 403, got {err.code}"
            return "Invalid Stripe-Signature correctly rejected (HTTP 403)"

    check("vr_api_health_and_security_headers", _check_health)
    check("commercial_api_status_and_db", _check_commercial_status)
    check("saas_pages_live", _check_pages)
    check("gzip_and_workspaces", _check_gzip_and_workspaces)
    check("stripe_webhook_hmac_guard", _check_stripe_webhook_rejects_bad_sig)

    failed = [c for c in results if c["status"] != "ok"]
    return {
        "base_url": base,
        "passed": len(failed) == 0,
        "ok_count": len(results) - len(failed),
        "fail_count": len(failed),
        "checks": results,
    }


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
    report = verify_deploy(target)
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["passed"] else 1)
