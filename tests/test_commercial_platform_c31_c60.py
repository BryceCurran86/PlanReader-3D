"""End-to-End Commercial Platform UAT Suite covering C31–C56."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from planreader_commercial.api_router import CommercialApiRouter, TokenBucketRateLimiter
from planreader_commercial.au_estimating_suite import (
    audit_trade_margin_guardrails,
    calculate_builder_pricing_waterfall,
    evaluate_ncc2022_residential_compliance,
    generate_au_material_purchase_orders,
)
from planreader_commercial.ops_and_lifecycle import (
    evaluate_quote_followups,
    export_redacted_support_bundle,
    prune_backup_archives,
    run_commercial_migrations,
)
from planreader_commercial.takeoff_quote_bridge import (
    bridge_takeoff_to_client_quote,
    load_onboarding_sample_project,
    render_quote_pdf_bytes,
)
from planreader_commercial.telemetry import StructuredTelemetry

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_c31_c35_takeoff_bridge_pdf_renderer_and_onboarding_samples() -> None:
    sample = load_onboarding_sample_project("lot16-residential")
    assert sample["vr_workspace_slug"] == "lot16"
    assert len(sample["trade_lines"]) >= 5

    company = {"company_id": "co_1", "name": "Suncoast Homes Pty Ltd", "abn": "12 345 678 901", "builder_licence": "QBCC 1500001"}

    # Unverified take-off must be blocked
    with pytest.raises(PermissionError):
        bridge_takeoff_to_client_quote(
            company=company,
            ordered_report={"commercial_publishable": False, "quantity_authorized": False},
            live_costing={"lines": sample["trade_lines"]},
            project_name=sample["project_name"],
            client_name="Jordan Client",
            client_email="jordan@example.com",
            estimator_name="Erin Estimator",
            signoff_hash=sample["signoff_hash"],
        )

    # Verified take-off bridges cleanly & renders a real PDF
    quote = bridge_takeoff_to_client_quote(
        company=company,
        ordered_report={"commercial_publishable": True, "quantity_authorized": True},
        live_costing={"lines": sample["trade_lines"]},
        project_name=sample["project_name"],
        client_name="Jordan Client",
        client_email="jordan@example.com",
        estimator_name="Erin Estimator",
        signoff_hash=sample["signoff_hash"],
    )
    pdf_bytes = render_quote_pdf_bytes(quote)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000

    # Verify Streamlit commercial panel wired in pb_planreader_v133_app.py
    launcher = (REPO_ROOT / "pb_planreader_v133_app.py").read_text(encoding="utf-8")
    assert "apply_commercial_suite" in launcher


def test_c36_c40_c55_commercial_rest_api_portal_esign_security_and_api_keys(tmp_path: Path) -> None:
    import pb_vr_local_suite_server as vr_srv

    router = CommercialApiRouter(tmp_path / "data", session_secret="s" * 40)
    handler = vr_srv.create_vr_handler(extra_roots=(tmp_path / "vr",), commercial_router=router)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # C55: Status + C39 Security Headers
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/commercial/status", timeout=5) as resp:
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
            status = json.loads(resp.read())
            assert status["service"] == "planreader-commercial-api"
            assert status["uptime_seconds"] >= 0

        # C36: Register company + owner
        reg_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/auth/register",
            data=json.dumps({
                "company_name": "Bayside Builders Pty Ltd",
                "abn": "11 222 333 444",
                "email": "boss@bayside.com.au",
                "full_name": "Taylor Boss",
                "password": "StrongPassword123!",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        reg = json.loads(urllib.request.urlopen(reg_req, timeout=5).read())
        token = reg["session"]["token"]
        company_id = reg["company"]["company_id"]

        # C40: Enterprise API key enforcement
        with pytest.raises(PermissionError, match="Business or Unlimited"):
            router.issue_enterprise_api_key(company_id=company_id)
        router.billing.set_subscription(company_id=company_id, plan_code="business", status="active")
        api_key = router.issue_enterprise_api_key(company_id=company_id, label="ERP Sync")
        assert router.verify_api_key(api_key["api_key"])["company_id"] == company_id

        # C36 + C38: Publish quote -> view live HTML portal -> client E-Sign acceptance
        q_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/quotes",
            data=json.dumps({
                "project_name": "Lot 16 New Home",
                "client_name": "Jordan Client",
                "client_email": "jordan@example.com",
                "estimator_name": "Taylor Boss",
                "signoff_hash": "0123456789abcdef",
                "trade_lines": [{"trade": "Carpentry", "description": "Framing", "unit": "m2", "quantity": 200, "unit_rate_aud": 220}],
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        published = json.loads(urllib.request.urlopen(q_req, timeout=5).read())
        share_token = published["portal"]["share_token"]

        portal_html = urllib.request.urlopen(f"http://127.0.0.1:{port}/portal/{share_token}", timeout=5).read().decode("utf-8")
        assert "Accept &amp; E-Sign Quote" in portal_html
        assert "Bayside Builders Pty Ltd" in portal_html

        acc_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/commercial/portal/{share_token}/accept",
            data=json.dumps({"signer_name": "Jordan Client"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        accepted = json.loads(urllib.request.urlopen(acc_req, timeout=5).read())
        assert accepted["status"] == "accepted"
        assert len(accepted["acceptance_receipt_hash"]) == 64

        # C39: Rate limiter unit check
        rl = TokenBucketRateLimiter(max_requests=2, window_seconds=60)
        assert rl.allow("10.0.0.1") is True
        assert rl.allow("10.0.0.1") is True
        assert rl.allow("10.0.0.1") is False
    finally:
        srv.shutdown()
        srv.server_close()


def test_c41_c45_au_ncc_compliance_purchase_orders_pricing_waterfall_and_guardrails() -> None:
    # C41: NCC 2022 compliance
    ncc = evaluate_ncc2022_residential_compliance(
        conditioned_floor_m2=210.0,
        total_glazing_m2=42.0,
        wet_area_floor_m2=24.5,
        bedrooms_count=4,
        storeys=1,
        climate_zone=2,
    )
    assert ncc["glazing_to_floor_pct"] == 20.0
    assert ncc["glazing_status"] == "pass_dts"
    assert ncc["min_ceiling_insulation_r"] == 4.1
    assert ncc["interconnected_smoke_alarms_min"] == 5

    # C42: Supplier Purchase Orders with AU pack rounding
    pos = generate_au_material_purchase_orders(
        net_wall_plaster_m2=420.0,
        net_ceiling_plaster_m2=210.0,
        paint_surface_m2=630.0,
        tile_surface_m2=65.0,
        slab_concrete_m3=28.4,
        wall_plate_linear_m=185.0,
    )
    assert pos["item_count"] == 6
    by_cat = {p["item"]: p for p in pos["purchase_orders"]}
    assert by_cat["10mm Standard Plasterboard 2400x1200"]["order_qty"] == 161
    assert by_cat["N25 Ready-Mix Concrete (0.2 m³ increments)"]["order_qty"] == 30.0

    # C43 + C44: Multi-region tax & exact-cent waterfall
    au_wf = calculate_builder_pricing_waterfall(direct_trade_cost=250_000.0, preliminaries_pct=8.0, contingency_pct=5.0, margin_pct=20.0, region_code="AU")
    assert au_wf["currency"] == "AUD"
    assert au_wf["tax_pct"] == 10.0
    assert au_wf["contract_total_inc_tax"] > au_wf["subtotal_ex_tax"] > au_wf["total_cost_base"] > 250_000.0

    nz_wf = calculate_builder_pricing_waterfall(direct_trade_cost=100_000.0, region_code="NZ")
    assert nz_wf["currency"] == "NZD"
    assert nz_wf["tax_pct"] == 15.0

    # C45: Margin guardrails
    guard = audit_trade_margin_guardrails([
        {"trade": "Carpentry", "subtotal_aud": 50000.0, "cost_aud": 40000.0},
        {"trade": "Tiling", "subtotal_aud": 10000.0, "cost_aud": 11500.0},
        {"trade": "Electrical", "subtotal_aud": 0.0, "cost_aud": 0.0},
    ])
    assert guard["passed"] is False
    assert guard["blocking_count"] == 2


def test_c51_c56_migrations_backup_retention_support_bundle_reminders_and_ci(tmp_path: Path) -> None:
    # C51: Idempotent migrations
    db = tmp_path / "mig.db"
    m1 = run_commercial_migrations(db)
    assert len(m1["newly_applied"]) == 2
    m2 = run_commercial_migrations(db)
    assert m2["newly_applied"] == []

    # C52: Backup retention pruner
    bdir = tmp_path / "backups"
    bdir.mkdir()
    for i in range(10):
        (bdir / f"backup_{i:02d}.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    pruned = prune_backup_archives(bdir, keep_latest=4)
    assert len(pruned["kept"]) == 4
    assert len(pruned["pruned"]) == 6

    # C53: Redacted support bundle
    tel = StructuredTelemetry(service="planreader")
    tel.emit("quote.error", level="ERROR", email="secret@client.com", token="tok_secret")
    bundle_zip = tmp_path / "support.zip"
    res = export_redacted_support_bundle(data_dir=tmp_path, output_zip=bundle_zip, telemetry=tel)
    assert res["preflight_ready"] is True
    with zipfile.ZipFile(bundle_zip, "r") as zf:
        ndjson = zf.read("telemetry.ndjson").decode("utf-8")
        assert "secret@client.com" not in ndjson
        assert "tok_secret" not in ndjson

    # C54: Quote expiry reminders
    now = datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)
    rem = evaluate_quote_followups(
        [
            {"quote_number": "Q-1", "client_name": "Soon", "valid_until": (now + timedelta(days=3)).isoformat(), "status": "sent"},
            {"quote_number": "Q-2", "client_name": "Late", "valid_until": (now - timedelta(days=2)).isoformat(), "status": "sent"},
            {"quote_number": "Q-3", "client_name": "Plenty", "valid_until": (now + timedelta(days=20)).isoformat(), "status": "sent"},
        ],
        now_utc=now,
    )
    assert len(rem["expiring_soon"]) == 1
    assert len(rem["expired"]) == 1
    assert len(rem["active"]) == 1

    # C56: CI workflow exists
    ci_file = REPO_ROOT / ".github" / "workflows" / "commercial-platform-gate.yml"
    assert ci_file.is_file()
    assert "test_commercial_platform_c31_c60.py" in ci_file.read_text(encoding="utf-8")
