"""AG-R24 End-to-End Local PlanReader-to-JobHub Residential Handoff Acceptance Test."""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_jobhub_publishing_contract import (
    DrawingRevisionPayload,
    ProjectIdentityPayload,
    PublishingMode,
    PublishingPackagePayload,
    QuantityLineItemPayload,
)
from pb_jobhub_publishing_pipeline import execute_jobhub_publishing
from planreader_commercial.au_estimating_suite import generate_au_material_purchase_orders
from planreader_commercial.quotes_and_exports import (
    ClientQuotePortal,
    build_branded_client_quote,
    build_vr_variation_order,
)
from planreader_commercial.takeoff_quote_bridge import render_quote_pdf_bytes


class _LocalJobHubBridge:
    kind = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE jobs (
                    id INTEGER PRIMARY KEY,
                    job_no TEXT NOT NULL,
                    job_name TEXT NOT NULL,
                    company_id TEXT NOT NULL
                );
                CREATE TABLE painting_takeoff_packages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    takeoff_no TEXT NOT NULL,
                    status TEXT NOT NULL,
                    interior_m2 REAL NOT NULL,
                    exterior_m2 REAL NOT NULL,
                    total_hours REAL NOT NULL,
                    total_litres REAL NOT NULL,
                    created_by TEXT NOT NULL,
                    notes TEXT NOT NULL
                );
                CREATE TABLE painting_takeoff_package_lines (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    package_id INTEGER NOT NULL,
                    section TEXT NOT NULL,
                    location TEXT NOT NULL,
                    substrate TEXT NOT NULL,
                    element TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    rate REAL NOT NULL,
                    total_price REAL NOT NULL
                );
                """
            )
            conn.execute(
                "INSERT INTO jobs (id, job_no, job_name, company_id) VALUES (?, ?, ?, ?)",
                (501, "LOT16-2026", "Lot 16 New Residence", "co_coastal"),
            )
            conn.execute(
                "INSERT INTO jobs (id, job_no, job_name, company_id) VALUES (?, ?, ?, ?)",
                (502, "OTHER-9999", "Wrong Tenant Job", "co_other"),
            )

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)


def test_ag_r24_end_to_end_planreader_to_jobhub_quote_accept_and_variation(tmp_path: Path) -> None:
    bridge = _LocalJobHubBridge(tmp_path / "local_jobhub.db")

    # 1. Authenticated residential take-off package (Lot 16)
    items = [
        QuantityLineItemPayload(
            row_id=1,
            section="Interior",
            location="Whole Dwelling",
            substrate="Plasterboard",
            finish_tag="P1",
            element="Internal Plasterboard Walls",
            unit="m2",
            quantity=385.4,
            rate=24.0,
            total_price=round(385.4 * 24.0, 2),
            authority_type=MeasurementAuthorityType.DOCUMENTED_DIMENSION,
            authority_status=AuthorityStatus.FIRM,
            confidence=0.98,
            source_page=3,
            geometry_ref="lot16-int-walls",
            approved_by="Senior Estimator",
            approved_at="2026-12-18T00:00:00Z",
            notes="Authenticated ordered wall inventory minus 26 openings",
        ),
        QuantityLineItemPayload(
            row_id=2,
            section="Exterior",
            location="Exterior",
            substrate="Cladding",
            finish_tag="E1",
            element="External Cladding & Eaves",
            unit="m2",
            quantity=182.6,
            rate=28.0,
            total_price=round(182.6 * 28.0, 2),
            authority_type=MeasurementAuthorityType.DOCUMENTED_DIMENSION,
            authority_status=AuthorityStatus.FIRM,
            confidence=0.97,
            source_page=3,
            geometry_ref="lot16-ext-walls",
            approved_by="Senior Estimator",
            approved_at="2026-12-18T00:00:00Z",
            notes="Authenticated exterior perimeter x 2590mm height",
        ),
    ]
    rev = DrawingRevisionPayload(
        drawing_issue="REV E",
        drawing_date="2026-12-18",
        sheet_count=12,
        source_files_hash=hashlib.sha256(b"lot16-rev-e").hexdigest(),
        file_names=["Lot16_RevE.pdf"],
    )
    pkg = PublishingPackagePayload(
        workspace_id=16,
        mode=PublishingMode.COMMERCIAL,
        project_identity=ProjectIdentityPayload(
            job_no="LOT16-2026",
            job_name="Lot 16 New Residence",
            site_address="Lot 16 Power St, QLD",
            builder_client="Coastal Homes Pty Ltd",
            estimator="Senior Estimator",
            target_jobhub_job_id=501,
        ),
        drawing_revision=rev,
        quantities=items,
        created_by="Senior Estimator",
        preflight_fingerprint=hashlib.sha256(b"preflight-ok").hexdigest(),
    )
    pkg.payload_hash = pkg.compute_payload_hash()

    # 2. Publish atomically into JobHub (full commercial gate enforced!)
    res = execute_jobhub_publishing(pkg, bridge, user_name="Senior Estimator")
    assert res["status"] == "Published"
    assert int(res["package_id"]) >= 1
    with bridge.connect() as conn:
        pkg_rows = conn.execute("SELECT job_id, interior_m2, exterior_m2 FROM painting_takeoff_packages").fetchall()
        line_rows = conn.execute("SELECT COUNT(*) FROM painting_takeoff_package_lines").fetchone()[0]
    assert len(pkg_rows) == 1 and pkg_rows[0][0] == 501
    assert line_rows == 2

    # 3. Duplicate handoff must be blocked (idempotency / zero double billing)
    with pytest.raises(RuntimeError, match="Duplicate package"):
        execute_jobhub_publishing(pkg, bridge, user_name="Senior Estimator")

    # 4. Wrong-tenant / mismatched job_no target must be blocked
    bad_pkg = PublishingPackagePayload(
        workspace_id=16,
        mode=PublishingMode.COMMERCIAL,
        project_identity=ProjectIdentityPayload(
            job_no="LOT16-2026",
            job_name="Lot 16 New Residence",
            site_address="Lot 16 Power St, QLD",
            builder_client="Coastal Homes Pty Ltd",
            estimator="Senior Estimator",
            target_jobhub_job_id=502,
        ),
        drawing_revision=rev,
        quantities=items,
        created_by="Senior Estimator",
        preflight_fingerprint=pkg.preflight_fingerprint,
    )
    bad_pkg.payload_hash = bad_pkg.compute_payload_hash()
    with pytest.raises(RuntimeError, match="conflicts"):
        execute_jobhub_publishing(bad_pkg, bridge, user_name="Senior Estimator")

    # 5. Branded Quote + A4 PDF + Client Portal E-Sign + VR Variation Order + Supplier POs
    quote = build_branded_client_quote(
        company={"company_id": "co_coastal", "name": "Coastal Homes Pty Ltd", "abn": "12 345 678 901", "builder_licence": "QBCC 1500001"},
        project_name="Lot 16 New Residence",
        client_name="Alex Homeowner",
        client_email="alex@example.com",
        trade_lines=[
            {"trade": "Painting", "description": "Interior walls 385.4 m2", "unit": "m2", "quantity": 385.4, "unit_rate_aud": 24.0},
            {"trade": "Painting", "description": "Exterior walls 182.6 m2", "unit": "m2", "quantity": 182.6, "unit_rate_aud": 28.0},
        ],
        estimator_name="Senior Estimator",
        signoff_hash=pkg.payload_hash[:16],
    )
    assert render_quote_pdf_bytes(quote).startswith(b"%PDF-")

    portal = ClientQuotePortal(portal_secret="local-jobhub-e2e-secret")
    share = portal.publish_share_link(quote)
    acceptance = portal.accept_quote(share_token=share["share_token"], signer_name="Alex Homeowner")
    assert acceptance["status"] == "accepted"

    vo = build_vr_variation_order(
        variation_number="VO-LOT16-001",
        project_name="Lot 16 New Residence",
        baseline_trades={"Painting": quote["subtotal_aud"]},
        edited_trades={"Painting": quote["subtotal_aud"] + 1250.0},
    )
    assert vo["delta_inc_gst_aud"] == pytest.approx(1375.0)

    pos = generate_au_material_purchase_orders(paint_surface_m2=385.4 + 182.6)
    assert pos["item_count"] == 1
    assert pos["purchase_orders"][0]["order_unit"] == "15L pails"
