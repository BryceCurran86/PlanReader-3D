"""Tests for actual uploaded PDF -> VR house export backend in pb_editable_3d_inspector_panel."""
from __future__ import annotations

import fitz
import pytest

from pb_editable_3d_inspector_panel import _prepare_source_pdf_vr_export_bundle


def _write_mini_floor_plan_pdf(path, *, extra_text: str = "") -> None:
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((40, 30), f"GROUND FLOOR PLAN  SCALE 1:100  {extra_text}", fontsize=10)
    page.insert_text((160, 180), "LIVING", fontsize=10)
    page.insert_text((360, 180), "BEDROOM", fontsize=10)
    page.insert_text((160, 310), "KITCHEN", fontsize=10)
    for rect in (
        fitz.Rect(100, 100, 500, 108),
        fitz.Rect(100, 380, 500, 388),
        fitz.Rect(100, 100, 108, 388),
        fitz.Rect(492, 100, 500, 388),
        fitz.Rect(280, 100, 286, 388),
    ):
        page.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
    for k in range(20):
        page.draw_line((40 + k * 5, 500), (43 + k * 5, 500), color=(0.5, 0.5, 0.5), width=0.4)
    doc.save(path)
    doc.close()


def test_prepare_source_pdf_vr_export_bundle_requires_confirmation_without_documented_height(tmp_path):
    pdf_path = tmp_path / "no_height_plan.pdf"
    _write_mini_floor_plan_pdf(pdf_path)

    # Without documented height and without user confirmation: immutable review scene ONLY.
    bundle = _prepare_source_pdf_vr_export_bundle(
        pdf_path, workspace_id=7, document_id=12, project_id="PROJ-NO-H", overlay_dpi=72
    )
    assert bundle["review_scene"]["readOnly"] is True
    assert bundle["source_height_authenticated"] is False
    assert bundle["design_copy"] is None
    assert len(bundle["overlay_bytes"]) > 1000

    # With explicit user-confirmed nominal height: editable local design copy is emitted with preview-only flags.
    confirmed = _prepare_source_pdf_vr_export_bundle(
        pdf_path,
        workspace_id=7,
        document_id=12,
        project_id="PROJ-NO-H",
        confirmed_nominal_height_m=2.55,
        overlay_dpi=72,
    )
    dc = confirmed["design_copy"]
    assert dc is not None
    assert dc["previewOnly"] is True
    assert dc["commercialPublicationAllowed"] is False
    assert dc["nominalAssumptions"]["wallHeightM"] == 2.55
    assert dc["nominalAssumptions"]["sourceHeightAuthenticated"] is False


def test_prepare_source_pdf_vr_export_bundle_distinguishes_tp_nominal_from_exact_fcl(tmp_path):
    pdf_path = tmp_path / "tp_nominal_plan.pdf"
    _write_mini_floor_plan_pdf(pdf_path, extra_text="FSL 68560  TP 71150  JL 70660")

    bundle = _prepare_source_pdf_vr_export_bundle(
        pdf_path, workspace_id=3, document_id=9, project_id="PROJ-TP", overlay_dpi=72
    )
    assert bundle["source_height_authenticated"] is True
    dc = bundle["design_copy"]
    assert dc is not None
    assert dc["nominalAssumptions"]["wallHeightM"] == 2.59
    assert dc["nominalAssumptions"]["exactCeilingHeightM"] is None
    assert dc["nominalAssumptions"]["nominalCeilingHeightM"] == 2.59
    assert dc["nominalAssumptions"]["nominalCeilingAuthority"] == "tp_fsl_nominal"


def test_prepare_source_pdf_vr_export_bundle_fails_closed_on_missing_pdf(tmp_path):
    with pytest.raises(FileNotFoundError, match="source_pdf_missing"):
        _prepare_source_pdf_vr_export_bundle(
            tmp_path / "does_not_exist.pdf", workspace_id=1, document_id=1, project_id="MISSING"
        )
