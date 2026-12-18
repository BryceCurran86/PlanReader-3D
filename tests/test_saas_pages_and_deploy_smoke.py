"""Tests for /pricing, Stripe Checkout API, /dashboard & scripts/verify_production_deploy.py."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.request
from pathlib import Path

from planreader_commercial.api_router import CommercialApiRouter
from scripts.verify_production_deploy import verify_deploy


def test_pricing_dashboard_checkout_and_deploy_smoke_script(tmp_path: Path) -> None:
    import pb_vr_local_suite_server as vr_srv

    ws_root = tmp_path / "data" / "vr_workspaces"
    wdir = ws_root / "lot16"
    wdir.mkdir(parents=True)
    (wdir / "review_scene.json").write_text(
        json.dumps({"objects": [{"id": f"w{i}"} for i in range(60)]}),
        encoding="utf-8",
    )

    router = CommercialApiRouter(tmp_path / "data", session_secret="k" * 40)
    handler = vr_srv.create_vr_handler(extra_roots=(ws_root,), commercial_router=router)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Checkout API
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/billing/checkout",
            data=json.dumps({"plan_code": "builder_pro", "company_id": "co_test"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        co = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert co["plan_code"] == "builder_pro"
        assert co["monthly_aud"] == 399.0

        # End-to-end production deploy smoke verifier
        report = verify_deploy(f"http://127.0.0.1:{port}")
        assert report["passed"] is True, json.dumps(report, indent=2)
        assert report["ok_count"] == 5
        assert report["fail_count"] == 0
    finally:
        srv.shutdown()
        srv.server_close()
