"""Tests for PR E: real-PDF RCP bridge and original-source acceptance runner."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import fitz
import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_universal_pdf_rcp_and_exclusion_bridge import (
    PdfMultiSheetRcpInventoryReceipt,
    extract_multisheet_rcp_inventory_from_pdf,
)
from tools import audit_no_job_specific_shared_rules as shared_audit
from tools.run_ag35_original_source_acceptance import run_original_source_acceptance


def _synthetic_rcp_pdf() -> bytes:
    dx, dy = 30.0, 12.0
    rooms = [(100, 100, 280, 240), (300, 100, 460, 240), (100, 300, 400, 380)]
    doc = fitz.open()
    rcp = doc.new_page(width=1000, height=700)
    for x0, y0, x1, y1 in rooms:
        t = 5.0
        for r in ((x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)):
            rcp.draw_rect(fitz.Rect(*r), color=None, fill=(0, 0, 0))
    rcp.insert_text((800, 600), "REFLECTED CEILING PLAN", fontsize=6)
    rcp.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    rcp.insert_text((800, 100), "CEILING MATERIAL LEGEND", fontsize=6)
    rcp.insert_text((800, 115), "GRID VINYL FACED PLASTER TILE", fontsize=6)
    rcp.insert_text((800, 125), "FPB FLUSHSET PLASTER BOARD", fontsize=6)
    rcp.insert_text((800, 135), "IP INSULATED COLDROOM PANEL", fontsize=6)
    # Room 1: GRID 2400; Room 2: IP 2400 (coldroom); Room 3: open-plan multi-mark (FPB + GRID)
    for (x, y), code, height in (
        ((182, 160), "GRID", "2400"),
        ((360, 160), "IP", "2400"),
        ((150, 340), "FPB", "3000"),
        ((330, 340), "GRID", "3000"),
    ):
        rcp.insert_text((x, y), code, fontsize=6)
        rcp.insert_text((x - 1, y + 9), height, fontsize=6)

    plan = doc.new_page(width=1000, height=700)
    plan.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    for x0, y0, x1, y1 in rooms:
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            plan.draw_line((a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), color=(0, 0, 0), width=0.48)
    return doc.tobytes()


def test_pdf_rcp_bridge_separates_resolved_coldroom_and_open_plan_abstained():
    raw = _synthetic_rcp_pdf()
    sha = hashlib.sha256(raw).hexdigest()
    inv = extract_multisheet_rcp_inventory_from_pdf(raw, expected_source_sha256=sha)
    assert inv.status == EvidenceResolutionStatus.CANDIDATE
    assert inv.rcp_pages == (1,)
    assert inv.registered_target_pages == (2,)
    assert len(inv.resolved_regions) == 1 and inv.resolved_regions[0].material_code == "GRID"
    assert len(inv.coldroom_panel_regions) == 1 and inv.coldroom_panel_regions[0].is_insulated_coldroom_panel is True
    assert len(inv.open_plan_abstained_regions) == 1
    assert inv.open_plan_abstained_regions[0].reason_code == "multiple_ceiling_marks_without_documented_division"
    assert inv.commercial_projection_allowed is False

    # SHA mismatch fails closed
    bad = extract_multisheet_rcp_inventory_from_pdf(raw, expected_source_sha256="0" * 64)
    assert bad.status == EvidenceResolutionStatus.ABSTAINED
    assert bad.reason_code == "source_sha256_mismatch"

    with pytest.raises(TypeError, match="producer-owned"):
        PdfMultiSheetRcpInventoryReceipt(
            receipt_id="forged",
            source_sha256=sha,
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
            legend_codes={},
        )


def test_pdf_rcp_bridge_has_zero_job_specific_rules():
    path = Path("pb_universal_pdf_rcp_and_exclusion_bridge.py")
    assert shared_audit.audit_shared_source(path.read_text(encoding="utf-8"), filename=str(path)) == ()


def test_acceptance_runner_handles_empty_dir_cleanly(tmp_path):
    rep = run_original_source_acceptance(tmp_path)
    assert rep["maryborough_rcp_bridge"]["status"] == "SOURCE_NOT_PRESENT"
    assert rep["three_laurel_22"]["status"] == "SOURCE_NOT_PRESENT"
    assert rep["live_app_verified"] is False
    assert rep["frozen120_score_granted"] is False


def test_pdf_rcp_bridge_on_private_original_maryborough_when_present():
    mb = os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH")
    if not mb or not Path(mb).is_file():
        pytest.skip("PLANREADER_ORIGINAL_MARYBOROUGH not set")
    inv = extract_multisheet_rcp_inventory_from_pdf(Path(mb).read_bytes())
    assert inv.status == EvidenceResolutionStatus.CANDIDATE
    assert inv.rcp_pages == (9,)
    assert len(inv.resolved_regions) >= 10
    assert len(inv.coldroom_panel_regions) >= 1
    assert len(inv.open_plan_abstained_regions) >= 1
    assert len(inv.figured_extents) >= 5
