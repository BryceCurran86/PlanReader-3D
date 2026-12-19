"""SaaS Launch Readiness Tests: Transactional Email, Postgres Adapter, /onboarding & Portal PDF."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.request
from pathlib import Path

from planreader_commercial.api_router import CommercialApiRouter
from planreader_commercial.email_service import TransactionalEmailService
from planreader_commercial.pg_store import (
    detect_database_backend,
    probe_database_health,
    translate_qmark_params_to_pyformat,
    translate_sqlite_ddl_to_postgres,
)


def test_transactional_email_sandbox_outbox_and_templates(tmp_path: Path) -> None:
    svc = TransactionalEmailService(outbox_dir=tmp_path / "outbox")
    assert svc.active_provider() == "sandbox"

    r1 = svc.send_quote_portal_invite(
        to_email="homeowner@example.com",
        client_name="Alex Homeowner",
        company_name="Coastal Homes Pty Ltd",
        quote_number="Q-20261218-ABC123",
        total_inc_gst_aud=412500.00,
        portal_url="https://planreader-vr-studio.onrender.com/portal/tok123",
    )
    assert r1["status"] == "queued_sandbox"

    r2 = svc.send_team_invite(
        to_email="estimator@coastal.com.au",
        company_name="Coastal Homes Pty Ltd",
        role="estimator",
        invite_url="https://planreader-3d.onrender.com/invite/inv123",
    )
    assert r2["status"] == "queued_sandbox"

    outbox_lines = (tmp_path / "outbox" / "email_outbox.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(outbox_lines) == 2
    assert "premier brushworks" not in "\n".join(outbox_lines).lower()


def test_postgres_adapter_detection_ddl_translation_and_health_probe(tmp_path: Path) -> None:
    pg_info = detect_database_backend("postgresql://pr_user:supersecret@db.internal:5432/planreader")
    assert pg_info["backend"] == "postgresql"
    assert "supersecret" not in pg_info["redacted_target"]
    assert "***" in pg_info["redacted_target"]

    ddl = "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, amt REAL)"
    pg_ddl = translate_sqlite_ddl_to_postgres(ddl)
    assert "SERIAL PRIMARY KEY" in pg_ddl
    assert "DOUBLE PRECISION" in pg_ddl

    sql = "SELECT * FROM users WHERE email = ? AND note != 'why?'"
    assert translate_qmark_params_to_pyformat(sql) == "SELECT * FROM users WHERE email = %s AND note != 'why?'"

    health = probe_database_health(sqlite_fallback_path=tmp_path / "health.db")
    assert health["ok"] is True
    assert health["backend"] == "sqlite"


def test_live_onboarding_page_status_and_portal_pdf_download(tmp_path: Path) -> None:
    import pb_vr_local_suite_server as vr_srv

    router = CommercialApiRouter(tmp_path / "data", session_secret="z" * 40)
    handler = vr_srv.create_vr_handler(extra_roots=(tmp_path / "vr",), commercial_router=router)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # 1. /onboarding HTML page
        onb_html = urllib.request.urlopen(f"http://127.0.0.1:{port}/onboarding", timeout=5).read().decode("utf-8")
        assert "Welcome to PlanReader 3D" in onb_html
        assert "/api/commercial/auth/register" in onb_html

        # 2. /api/commercial/status includes DB health & email provider
        status = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/commercial/status", timeout=5).read())
        assert status["database"]["ok"] is True
        assert status["email_provider"] == "sandbox"

        # 3. Register -> Publish quote (triggers sandbox email) -> Download A4 PDF via portal endpoint
        reg_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/auth/register",
            data=json.dumps({
                "company_name": "Suncoast Homes",
                "abn": "12 345 678 901",
                "email": "owner@suncoast.com.au",
                "password": "StrongPassword123!",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        reg = json.loads(urllib.request.urlopen(reg_req, timeout=5).read())
        tok = reg["session"]["token"]

        q_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/quotes",
            data=json.dumps({
                "project_name": "Lot 16 New Home",
                "client_name": "Sam Client",
                "client_email": "sam@example.com",
                "estimator_name": "Owner",
                "signoff_hash": "0123456789abcdef",
                "trade_lines": [{"trade": "Carpentry", "description": "Framing", "unit": "m2", "quantity": 210, "unit_rate_aud": 225}],
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"},
            method="POST",
        )
        pub = json.loads(urllib.request.urlopen(q_req, timeout=5).read())
        assert pub["email"]["status"] == "queued_sandbox"

        share_token = pub["portal"]["share_token"]
        pdf_bytes = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/commercial/portal/{share_token}/pdf", timeout=5).read()
        assert pdf_bytes.startswith(b"%PDF-")
        assert len(pdf_bytes) > 1000
    finally:
        srv.shutdown()
        srv.server_close()
