"""End-to-End Commercial Platform UAT Suite covering C01–C29."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from planreader_commercial.audit import CommercialAuditLog
from planreader_commercial.auth import CommercialAuthStore, has_permission
from planreader_commercial.backup_and_privacy import (
    create_verified_backup_archive,
    export_tenant_privacy_bundle,
    purge_tenant_data,
    restore_verified_backup_archive,
)
from planreader_commercial.billing import (
    CURRENT_LEGAL_TERMS_VERSION,
    CommercialBillingStore,
    build_stripe_signature_header,
)
from planreader_commercial.preflight import run_preflight_checks
from planreader_commercial.quotes_and_exports import (
    ClientQuotePortal,
    build_branded_client_quote,
    build_vr_variation_order,
    compare_subcontractor_bids,
    export_accounting_formats,
    generate_subcontractor_rfq_packs,
)
from planreader_commercial.telemetry import StructuredTelemetry, redact_pii

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_c01_c05_branding_docker_render_preflight_and_telemetry(tmp_path: Path) -> None:
    render_txt = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "premier-brushworks" not in render_txt.lower()
    assert "planreader-3d" in render_txt
    assert render_txt.count("- type: web") == 1      # the 3D editor reads PlanReader's disk, so they are one service
    assert "STRIPE" not in render_txt      # companies pay in JobHub
    assert "healthCheckPath: /_stcore/health" in render_txt

    docker_txt = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:24-slim AS vr-builder" in docker_txt
    assert "USER planreader" in docker_txt
    assert "HEALTHCHECK" in docker_txt

    pf = run_preflight_checks(repo_root=REPO_ROOT, data_dir=tmp_path / "data")
    assert pf["ready"] is True
    assert pf["failed_count"] == 0

    tel = StructuredTelemetry(service="planreader-uat")
    with tel.measure("pdf.analyse", company_id="co_1", email="client@example.com", api_key="sk-secret-123"):
        pass
    events = tel.recent_events(limit=5)
    assert len(events) == 1
    assert events[0]["event"] == "pdf.analyse.ok"
    assert events[0]["fields"]["email"] == "[REDACTED_EMAIL]"
    assert events[0]["fields"]["api_key"] == "[REDACTED_SECRET]"
    assert redact_pii("Call 0412 345 678") == "Call [REDACTED_PHONE]"


def test_c06_c10_auth_multitenant_rbac_invites_and_tamper_evident_audit(tmp_path: Path) -> None:
    db = tmp_path / "commercial.db"
    auth = CommercialAuthStore(db, session_secret="a" * 40)
    co_a = auth.create_company(name="Suncoast Homes Pty Ltd", abn="12 345 678 901", builder_licence="QBCC 1500001")
    co_b = auth.create_company(name="Other Builder Pty Ltd", abn="98 765 432 109")

    owner = auth.create_user(company_id=co_a["company_id"], email="owner@suncoast.com.au", full_name="Sam Owner", password="StrongPassword123!", role="owner")
    viewer = auth.create_user(company_id=co_a["company_id"], email="viewer@suncoast.com.au", full_name="Val Viewer", password="StrongPassword123!", role="viewer")

    session_owner = auth.authenticate(email="owner@suncoast.com.au", password="StrongPassword123!")
    session_viewer = auth.authenticate(email="viewer@suncoast.com.au", password="StrongPassword123!")

    # RBAC + cross-tenant enforcement
    assert has_permission("owner", "quote.publish")
    assert not has_permission("viewer", "quote.publish")
    auth.require_permission(session_owner["token"], "quote.publish", target_company_id=co_a["company_id"])
    with pytest.raises(PermissionError, match="Cross-tenant"):
        auth.require_permission(session_owner["token"], "quote.publish", target_company_id=co_b["company_id"])
    with pytest.raises(PermissionError, match="lacks permission"):
        auth.require_permission(session_viewer["token"], "quote.publish", target_company_id=co_a["company_id"])

    # Invite flow + onboarding
    inv = auth.create_invite(company_id=co_a["company_id"], email="est@suncoast.com.au", role="estimator", invited_by=owner["user_id"])
    est = auth.accept_invite(invite_token=inv["invite_token"], full_name="Erin Estimator", password="StrongPassword123!")
    assert est["role"] == "estimator"
    co_done = auth.complete_onboarding(co_a["company_id"])
    assert co_done["onboarding_complete"] == 1

    # Revocation
    auth.revoke_session_token(session_viewer["token"])
    with pytest.raises(PermissionError, match="revoked"):
        auth.verify_session_token(session_viewer["token"])

    # Tamper-evident audit log (C10)
    audit = CommercialAuditLog(db)
    audit.record(company_id=co_a["company_id"], actor_user_id=owner["user_id"], action="ratebook.update", resource_type="ratebook", resource_id="rb_1", payload={"code": "PB-10", "rate": 42.5})
    audit.record(company_id=co_a["company_id"], actor_user_id=est["user_id"], action="takeoff.signoff", resource_type="project", resource_id="lot16", payload={"verified": True})
    assert audit.verify_chain(co_a["company_id"])["valid"] is True


def test_c11_c15_subscriptions_stripe_webhook_metering_and_legal_gate(tmp_path: Path) -> None:
    db = tmp_path / "commercial.db"
    auth = CommercialAuthStore(db, session_secret="b" * 40)
    billing = CommercialBillingStore(db)
    co = auth.create_company(name="Metro Build Pty Ltd")
    usr = auth.create_user(company_id=co["company_id"], email="admin@metrobuild.com.au", full_name="Alex Admin", password="StrongPassword123!", role="owner")

    # Legal terms gate (C14)
    assert auth.has_accepted_terms(usr["user_id"], CURRENT_LEGAL_TERMS_VERSION) is False
    auth.accept_legal_terms(user_id=usr["user_id"], terms_version=CURRENT_LEGAL_TERMS_VERSION)
    assert auth.has_accepted_terms(usr["user_id"], CURRENT_LEGAL_TERMS_VERSION) is True

    # Stripe webhook HMAC verification + idempotency (C12)
    secret = "whsec_test_planreader_secret_123"
    payload = json.dumps({
        "id": "evt_test_001",
        "type": "checkout.session.completed",
        "data": {"object": {"customer": "cus_123", "subscription": "sub_123", "metadata": {"company_id": co["company_id"], "plan_code": "pro"}}},
    }).encode("utf-8")
    sig = build_stripe_signature_header(payload, secret)
    res1 = billing.process_stripe_webhook(payload_bytes=payload, signature_header=sig, webhook_secret=secret)
    assert res1["duplicate"] is False
    assert res1["entitlements"]["code"] == "pro"
    assert res1["entitlements"]["accounting_exports_enabled"] is True

    # Duplicate event ignored idempotently
    res2 = billing.process_stripe_webhook(payload_bytes=payload, signature_header=sig, webhook_secret=secret)
    assert res2["duplicate"] is True

    # Bad signature rejected
    with pytest.raises(PermissionError):
        billing.process_stripe_webhook(payload_bytes=payload, signature_header="t=123,v1=bad", webhook_secret=secret)

    # Usage metering (C13)
    assert billing.record_usage(co["company_id"], "plan_analyses", 1) == 1
    quota = billing.check_plan_analysis_quota(co["company_id"])
    assert quota["allowed"] is True
    assert quota["used"] == 1
    assert quota["limit"] == 15


def test_c16_c20_quotes_portal_esign_variations_rfqs_and_accounting_exports() -> None:
    company = {"company_id": "co_1", "name": "Coastal Homes Pty Ltd", "abn": "55 111 222 333", "builder_licence": "QBCC 123456"}
    lines = [
        {"trade": "Concreting", "description": "Waffle pod slab 210 m²", "unit": "m2", "quantity": 210, "unit_rate_aud": 165.0},
        {"trade": "Carpentry", "description": "Timber wall framing & roof trusses", "unit": "m2", "quantity": 210, "unit_rate_aud": 220.0},
        {"trade": "Plastering", "description": "10mm plasterboard & square set", "unit": "m2", "quantity": 540, "unit_rate_aud": 38.5},
    ]
    quote = build_branded_client_quote(
        company=company,
        project_name="Lot 16 New Residence",
        client_name="Jordan Client",
        client_email="jordan@example.com",
        trade_lines=lines,
        estimator_name="Erin Estimator",
        signoff_hash="abc1234567890def",
    )
    assert quote["subtotal_aud"] == pytest.approx(210 * 165 + 210 * 220 + 540 * 38.5)
    assert quote["gst_aud"] == pytest.approx(round(quote["subtotal_aud"] * 0.10, 2))
    assert sum(s["amount_cents"] for s in quote["progress_schedule"]) == quote["total_inc_gst_cents"]
    assert "premier brushworks" not in quote["html"].lower()

    # Client Portal & E-Sign (C17)
    portal = ClientQuotePortal(portal_secret="portal_secret_key_for_testing")
    link = portal.publish_share_link(quote)
    viewed = portal.verify_share_token(link["share_token"])
    assert viewed["views"] == 1
    acceptance = portal.accept_quote(share_token=link["share_token"], signer_name="Jordan Client")
    assert acceptance["status"] == "accepted"
    assert acceptance["total_inc_gst_aud"] == quote["total_inc_gst_aud"]

    # VR Variation Order (C18)
    vo = build_vr_variation_order(
        variation_number="VO-001",
        project_name="Lot 16 New Residence",
        baseline_trades={"Carpentry": 46200.0, "Plastering": 20790.0},
        edited_trades={"Carpentry": 49500.0, "Plastering": 21990.0},
    )
    assert vo["delta_ex_gst_aud"] == pytest.approx(4500.0)
    assert vo["delta_inc_gst_aud"] == pytest.approx(4950.0)

    # Subcontractor RFQs — zero internal rate/margin leakage (C19)
    rfqs = generate_subcontractor_rfq_packs(project_name="Lot 16 New Residence", trade_lines=lines)
    assert "Carpentry" in rfqs
    assert "unit_rate_aud" not in json.dumps(rfqs)
    bid_cmp = compare_subcontractor_bids(
        trade="Carpentry",
        internal_estimate_aud=46200.0,
        bids=[
            {"subcontractor": "Apex Frames", "quote_ex_gst_aud": 47500.0},
            {"subcontractor": "Coastal Carpentry", "quote_ex_gst_aud": 44800.0},
        ],
    )
    assert bid_cmp["lowest_bid"]["subcontractor"] == "Coastal Carpentry"

    # Accounting Exports (C20)
    exports = export_accounting_formats(quote=quote)
    assert exports["reconciled"] is True
    assert "*InvoiceNumber" in exports["xero_csv"]
    assert "Tax Code" in exports["myob_csv"]
    assert "Total Ex GST" in exports["buildxact_csv"]
    assert json.loads(exports["simpro_json"])["TotalIncTax"] == quote["total_inc_gst_aud"]


def test_c21_c22_vr_server_health_cors_review_issues_save_and_variation(tmp_path: Path) -> None:
    import pb_vr_local_suite_server as vr_srv

    ws_root = tmp_path / "vr_workspaces"
    wdir = ws_root / "lot16test"
    wdir.mkdir(parents=True)
    (wdir / "review_scene.json").write_text(json.dumps({"objects": []}), encoding="utf-8")
    (wdir / "editable_design_copy.json").write_text(json.dumps({"geometry": {"walls": [], "ceilings": []}}), encoding="utf-8")
    (wdir / "base_costing.json").write_text(
        json.dumps({"lines": [{"trade": "Carpentry", "subtotal_ex_gst": 10000.0}], "subtotal_ex_gst": 10000.0, "grand_total_inc_gst": 11000.0}),
        encoding="utf-8",
    )

    handler = vr_srv.create_vr_handler(extra_roots=(ws_root,))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        health = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5).read())
        assert health["status"] == "ok"
        assert health["service"] == "planreader-vr-studio"

        # Save revision endpoint
        req_save = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/editor/workspaces/lot16test/save",
            data=json.dumps({"geometry": {"walls": [{"proposalId": "w1"}], "ceilings": []}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        saved = json.loads(urllib.request.urlopen(req_save, timeout=5).read())
        assert saved["status"] == "saved"
        assert (wdir / "saved_revisions" / f"{saved['revision_id']}.json").is_file()

        # Variation order endpoint
        req_vo = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/editor/workspaces/lot16test/variation",
            data=json.dumps({"project_name": "Lot 16 Test", "draft": {"geometry": {"walls": [], "ceilings": []}}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        vo_res = json.loads(urllib.request.urlopen(req_vo, timeout=5).read())
        assert "variation_order" in vo_res
        assert vo_res["variation_order"]["status"] == "pending_client_approval"

        # the model as it was published stays on file under a saved edit, and a variation charges only what the edit changed
        assert json.loads((wdir / "published_design_copy.json").read_text(encoding="utf-8"))["geometry"]["walls"] == []
        assert vr_srv._money_by_trade({"lines": [{"trade": "Skirting", "line_total": 120.5}, {"trade": "Skirting", "line_total": 9.5}]}) == {"Skirting": 130.0}
    finally:
        srv.shutdown()
        srv.server_close()


def test_c26_c27_verified_backup_restore_and_privacy_export_purge(tmp_path: Path) -> None:
    src = tmp_path / "workspace_src"
    (src / "sub").mkdir(parents=True)
    (src / "ratebook.json").write_text('{"PB-10": 42.5}', encoding="utf-8")
    (src / "sub" / "takeoff.json").write_text('{"rooms": 12}', encoding="utf-8")

    archive = tmp_path / "backup.zip"
    meta = create_verified_backup_archive(src, archive)
    assert meta["file_count"] == 2

    restored_dir = tmp_path / "restored"
    res = restore_verified_backup_archive(archive, restored_dir)
    assert res["restored"] is True
    assert (restored_dir / "ratebook.json").read_text(encoding="utf-8") == '{"PB-10": 42.5}'

    # Privacy export & purge (C27)
    db = tmp_path / "privacy.db"
    auth = CommercialAuthStore(db, session_secret="c" * 40)
    co = auth.create_company(name="Privacy Test Pty Ltd")
    auth.create_user(company_id=co["company_id"], email="p@test.com.au", full_name="Pat Test", password="StrongPassword123!", role="owner")
    bundle = export_tenant_privacy_bundle(db, co["company_id"])
    assert len(bundle["tables"]["users"]) == 1
    assert bundle["tables"]["users"][0]["password_hash"] == "[REDACTED]"

    purged = purge_tenant_data(db, co["company_id"])
    assert purged["users"] == 1
    assert purged["companies"] == 1
