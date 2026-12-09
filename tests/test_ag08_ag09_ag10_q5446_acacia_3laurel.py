"""Tests for AG08 (Q5446), AG09 (Acacia), and AG10 (3Laurel)."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path

import fitz
import pytest

import pb_gptmax_q5446_original_family_customer_append as q5446_append
from pb_gpt1_q5446_alfresco_original_customer import OriginalQ5446AlfrescoCustomerResult
from pb_gpt1_q5446_original_area_schedule_shadow import SOURCE_SHA256 as Q5446_SHA
from pb_gpt1_q5446_source_declared_area_firm_handoff import Q5446_DOCUMENT_ID, Q5446_PROJECT_ID
from pb_gptmax_q5446_original_tiled_floor_customer import OriginalQ5446TiledFloorCustomerResult
from pb_migration_contracts import QuantityEvidence
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    CommercialTakeoffSourceTrace,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_acacia_finish_specification_admission import (
    AcaciaFinishSpecificationAdmissionReceipt,
    admit_acacia_companion_finish_specification,
)
from pb_source_closed_run_export import seal_source_closed_run
import pb_source_native_tiled_room_face_authority as tiled_auth
from pb_three_laurel_22_finish_combined_customer import ThreeLaurelCombinedSourceCustomerResult
from pb_three_laurel_wet_dry_surface_audit import (
    ThreeLaurelWetDryAuditReceipt,
    audit_three_laurel_wet_dry_surface_integration,
    verify_original_three_laurel_wet_dry_surfaces,
)
from tools.pb_gpt1_acacia_source_packet import (
    ACACIA_ORIGINAL_SHA256,
    AcaciaOriginalPackage,
    inspect_acacia_original_file,
)


# ---------------------------------------------------------------------------
# AG08: Q5446 finished-floor production integration
# ---------------------------------------------------------------------------


def test_find_unique_native_tiled_room_face_rejects_bad_sha256():
    doc = fitz.open()
    try:
        page = doc.new_page(width=200, height=200)
        assert tiled_auth.find_unique_native_tiled_room_face(
            page=page, page_number=1, room_label="ENS", source_sha256="not-a-sha"
        ) is None
    finally:
        doc.close()


def _make_sealed_q5446_item(
    *,
    qid: str,
    entity_id: str,
    family: str,
    value: float,
    is_alfresco: bool = False,
):
    meta = {
        "source_sha256": Q5446_SHA,
        "revision_id": "rev_q5446",
        "snapshot_id": "snap_q5446",
        "page_id": "1",
        "viewport_id": "vp_q5446",
        "figured_dimension_ids": (f"dim_w_{qid}", f"dim_d_{qid}"),
    }
    if is_alfresco:
        sem_key = f"{family}:{entity_id}"
    else:
        sem_key = f"floor_finish_area:{entity_id}:TILES:TILED"
        meta["tiled_floor_finish_authorized"] = True
        meta["net_internal_finished_face_authorized"] = True
        meta["canonical_floor_id"] = entity_id
        meta["finish_code"] = "TILES"
        meta["semantic_finish"] = "TILED"
        meta["finish_system"] = "Tiles"
        meta["element"] = "Floor finish area"
    qty = QuantityEvidence(
        quantity_id=qid,
        family=family,
        semantic_key=sem_key,
        value=value,
        unit="m2",
        input_entity_ids=(entity_id,),
        evidence_ids=(f"ev_{qid}",),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata=meta,
    )
    trace = CommercialTakeoffSourceTrace(
        workspace_id=1,
        project_id=Q5446_PROJECT_ID,
        document_id=Q5446_DOCUMENT_ID,
        revision_id="rev_q5446",
        current_revision_id="rev_q5446",
        source_sha256=Q5446_SHA,
        source_page="1",
        viewport_id="vp_q5446",
        canonical_entity_ids=(entity_id,),
        evidence_ids=(f"ev_{qid}",),
        metadata={"snapshot_id": "snap_q5446"},
    )
    authority = CommercialMeasurementAuthority(
        method="figured_dimension",
        figured_dimension_ids=(f"dim_w_{qid}", f"dim_d_{qid}"),
    )
    sealed = seal_source_closed_run(
        [qty], project_id=Q5446_PROJECT_ID, traces_by_quantity_id={qid: trace}
    )
    row = quantity_evidence_to_takeoff_output_row(qty, trace=trace, authority=authority)
    assert row is not None
    if is_alfresco:
        return OriginalQ5446AlfrescoCustomerResult(
            status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
            reason_codes=("ok",),
            quantity=qty,
            trace=trace,
            sealed_run=sealed,
            customer_rows=(row,),
        )
    return OriginalQ5446TiledFloorCustomerResult(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
        reason_codes=("ok",),
        quantity=qty,
        trace=trace,
        sealed_run=sealed,
        customer_rows=(row,),
    )


def test_q5446_all_authenticated_floors_strict_and_partial_modes(monkeypatch):
    alf = _make_sealed_q5446_item(qid="q_alf", entity_id="ent_alf", family="floor_area", value=12.0, is_alfresco=True)
    g_ens = _make_sealed_q5446_item(qid="q_gens", entity_id="ent_gens", family="floor_finish_area", value=4.25)
    g_ldry = _make_sealed_q5446_item(qid="q_gldry", entity_id="ent_gldry", family="floor_finish_area", value=4.21)
    f_ens = _make_sealed_q5446_item(qid="q_fens", entity_id="ent_fens", family="floor_finish_area", value=5.97)
    f_bath = _make_sealed_q5446_item(qid="q_fbath", entity_id="ent_fbath", family="floor_finish_area", value=4.13)
    g_liv = _make_sealed_q5446_item(qid="q_gliv", entity_id="ent_gliv", family="floor_finish_area", value=13.28)

    monkeypatch.setattr(q5446_append, "issue_original_q5446_alfresco_customer_area", lambda *_a, **_k: alf)
    monkeypatch.setattr(q5446_append, "issue_original_q5446_ground_ensuite_tiled_floor", lambda *_a, **_k: g_ens)
    monkeypatch.setattr(q5446_append, "issue_original_q5446_ground_laundry_tiled_floor", lambda *_a, **_k: g_ldry)
    monkeypatch.setattr(q5446_append, "issue_original_q5446_first_ensuite_tiled_floor", lambda *_a, **_k: f_ens)
    monkeypatch.setattr(q5446_append, "issue_original_q5446_first_bathroom_tiled_floor", lambda *_a, **_k: f_bath)
    monkeypatch.setattr(q5446_append, "issue_original_q5446_ground_living_porcelain_floor", lambda *_a, **_k: g_liv)

    full = q5446_append.issue_original_q5446_all_authenticated_floors_customer("p.pdf", "i.pdf", "s.pdf", require_all_six=True)
    assert full.status == "ALL_SIX_Q5446_FLOORS_CUSTOMER_VERIFIED"
    assert len(full.customer_rows) == 6
    assert full.abstained_room_reasons == ()

    # Now simulate LIVING abstaining upstream
    abstained_liv = OriginalQ5446TiledFloorCustomerResult(
        status="ABSTAIN", reason_codes=("source_living_finished_face_unavailable",)
    )
    monkeypatch.setattr(q5446_append, "issue_original_q5446_ground_living_porcelain_floor", lambda *_a, **_k: abstained_liv)

    strict = q5446_append.issue_original_q5446_all_authenticated_floors_customer("p.pdf", "i.pdf", "s.pdf", require_all_six=True)
    assert strict.status == "ABSTAIN"
    assert strict.abstained_room_reasons == (("ground_living_porcelain", ("source_living_finished_face_unavailable",)),)

    partial = q5446_append.issue_original_q5446_all_authenticated_floors_customer("p.pdf", "i.pdf", "s.pdf", require_all_six=False)
    assert partial.status == "PARTIAL_AUTHENTICATED_FLOORS_CUSTOMER_VERIFIED"
    assert len(partial.customer_rows) == 5
    assert partial.abstained_room_reasons == (("ground_living_porcelain", ("source_living_finished_face_unavailable",)),)


# ---------------------------------------------------------------------------
# AG09: Acacia finish specifications and production admission (H15)
# ---------------------------------------------------------------------------


def _verified_acacia_pkg(region: str = "Brisbane") -> AcaciaOriginalPackage:
    return AcaciaOriginalPackage(
        status="ORIGINAL_ROLES_AUTHENTICATED_REVIEW_ONLY",
        reason="verified",
        source_sha256=ACACIA_ORIGINAL_SHA256[region],
        region=region,
        source_pages=10,
        original_byte_roles_verified=True,
    )


def _acacia_spec_bytes(region: str = "Brisbane", *, extra_line: str = "") -> bytes:
    lines = [
        f"Acacia House {region} Design Options - Finish Schedule",
        "floor_finish | Living & Dining | FL1 | Hybrid Timber Flooring",
        "wet_area_tile | Bathroom | WT1 | 300x600 Ceramic Floor and Wall Tile",
        "ceiling_lining | Internal Rooms | CL1 | 10mm Flush Set Plasterboard",
    ]
    if extra_line:
        lines.append(extra_line)
    return "\n".join(lines).encode("utf-8")


def test_acacia_finish_specification_admission_and_governance_gates():
    pkg = _verified_acacia_pkg("Brisbane")
    spec = _acacia_spec_bytes("Brisbane")
    receipt = admit_acacia_companion_finish_specification(
        pkg, companion_spec_bytes=spec, expected_spec_sha256=sha256(spec).hexdigest()
    )
    assert receipt.status == "FINISH_SPECIFICATION_ADMITTED"
    assert receipt.region == "Brisbane"
    assert receipt.package_roles_verified is True
    assert receipt.regional_spec_bound is True
    assert receipt.finish_material_authorized is True
    assert receipt.commercial_quantities_authorized is False
    assert receipt.frozen120_score_authorized is False
    assert len(receipt.specifications) == 3

    # PDF companion specification also works
    doc = fitz.open()
    try:
        p = doc.new_page(width=600, height=400)
        p.insert_text((40, 60), "Acacia House Sydney Design Options", fontsize=10)
        p.insert_text((40, 80), "Living Flooring: Porcelain Floor Tile 600x600", fontsize=10)
        p.insert_text((40, 100), "Main Ceiling: 10mm Gyprock Plasterboard", fontsize=10)
        pdf_spec = doc.tobytes()
    finally:
        doc.close()
    syd_receipt = admit_acacia_companion_finish_specification(
        _verified_acacia_pkg("Sydney"), companion_spec_bytes=pdf_spec
    )
    assert syd_receipt.status == "FINISH_SPECIFICATION_ADMITTED"
    assert len(syd_receipt.specifications) == 2
    assert syd_receipt.commercial_quantities_authorized is False


def test_acacia_finish_spec_rejects_cross_region_conflicts_and_forged_seals():
    bris_pkg = _verified_acacia_pkg("Brisbane")
    # Cross-region mismatch fails closed
    wrong_reg = admit_acacia_companion_finish_specification(
        bris_pkg, companion_spec_bytes=_acacia_spec_bytes("Sydney")
    )
    assert wrong_reg.status == "ABSTAINED"
    assert wrong_reg.reason == "companion_spec_region_missing_or_mismatch"

    # Multi-region ambiguous spec fails closed
    ambig = admit_acacia_companion_finish_specification(
        bris_pkg,
        companion_spec_bytes=_acacia_spec_bytes("Brisbane", extra_line="Also applies to Melbourne"),
    )
    assert ambig.status == "ABSTAINED"
    assert ambig.reason == "companion_spec_ambiguous_multi_region"

    # Conflicting specifications for same (surface_role, room_scope) fail closed
    conflict = admit_acacia_companion_finish_specification(
        bris_pkg,
        companion_spec_bytes=_acacia_spec_bytes(
            "Brisbane", extra_line="floor_finish | Living & Dining | FL2 | Carpet Tile"
        ),
    )
    assert conflict.status == "ABSTAINED"
    assert conflict.reason == "companion_spec_finish_conflict"
    assert conflict.conflict_keys == ("floor_finish:living & dining",)

    # Unverified drawing package fails closed
    unverified = replace(bris_pkg, original_byte_roles_verified=False)
    assert admit_acacia_companion_finish_specification(
        unverified, companion_spec_bytes=_acacia_spec_bytes("Brisbane")
    ).status == "ABSTAINED"

    # Producer seal protection
    with pytest.raises(TypeError, match="producer-owned"):
        AcaciaFinishSpecificationAdmissionReceipt(
            receipt_id="forged",
            status="FINISH_SPECIFICATION_ADMITTED",
            reason="forged",
            region="Brisbane",
            drawing_source_sha256="a" * 64,
            spec_source_sha256="b" * 64,
        )


def test_acacia_private_originals_bind_cleanly_when_present():
    base = os.environ.get("PLANREADER_ACACIA_ORIGINAL_DIR")
    if not base or not Path(base).is_dir():
        pytest.skip("PLANREADER_ACACIA_ORIGINAL_DIR not set")
    for region, fname in (
        ("Sydney", "01_acacia_sydney.pdf"),
        ("Melbourne", "02_acacia_melbourne.pdf"),
        ("Brisbane", "03_acacia_brisbane.pdf"),
    ):
        pdf = Path(base) / fname
        if not pdf.is_file():
            continue
        pkg = inspect_acacia_original_file(pdf, expected_region=region)
        assert pkg.status == "ORIGINAL_ROLES_AUTHENTICATED_REVIEW_ONLY"
        rec = admit_acacia_companion_finish_specification(
            pkg, companion_spec_bytes=_acacia_spec_bytes(region)
        )
        assert rec.status == "FINISH_SPECIFICATION_ADMITTED"
        assert rec.commercial_quantities_authorized is False


# ---------------------------------------------------------------------------
# AG10: 3Laurel wet/dry surface measurement integration (H31)
# ---------------------------------------------------------------------------


def test_three_laurel_wet_dry_audit_rejects_invalid_and_forged():
    bad = ThreeLaurelCombinedSourceCustomerResult("ABSTAIN", ("missing",))
    res = audit_three_laurel_wet_dry_surface_integration(bad)
    assert res.status == "ABSTAINED"
    assert res.bijection_verified is False

    with pytest.raises(TypeError, match="producer-owned"):
        ThreeLaurelWetDryAuditReceipt(
            receipt_id="forged",
            status="WET_DRY_INTEGRATION_VERIFIED",
            reason_codes=(),
            source_sha256="0" * 64,
            total_rows=22,
            dry_vinyl_floor_count=3,
            wet_tiled_floor_count=4,
            wet_wall_tile_count=8,
            ceiling_lining_count=7,
            dry_vinyl_floor_area_m2=1.0,
            wet_tiled_floor_area_m2=1.0,
            wet_wall_tile_area_m2=1.0,
            ceiling_lining_area_m2=1.0,
            bijection_verified=True,
        )


def test_three_laurel_wet_dry_audit_positive_and_tamper_detection():
    from pb_three_laurel_22_finish_combined_customer import PROJECT as TL_PROJECT, SOURCE_SHA as TL_SHA

    specs = (
        [("floor_finish_area", "Vinyl", f"vinyl_{i}", 10.0 + i) for i in range(3)]
        + [("floor_finish_area", "Tiles", f"wet_fl_{i}", 4.0 + i) for i in range(4)]
        + [("wall_finish_area", "Tiles", f"wet_wt_{i}", 6.0 + i) for i in range(8)]
        + [("ceiling_lining", "GYPROCK", f"ceil_{i}", 12.0 + i) for i in range(7)]
    )
    quantities = []
    traces = {}
    rows = []
    for idx, (fam, finish_sys, loc, val) in enumerate(specs):
        qid = f"tl_q_{idx}"
        ent = f"tl_ent_{idx}"
        dims = (f"dim_w_{idx}", f"dim_d_{idx}")
        meta = {
            "source_sha256": TL_SHA,
            "revision_id": "rev_tl",
            "snapshot_id": "snap_tl",
            "page_id": "1",
            "viewport_id": "vp_tl",
            "finish_system": finish_sys,
            "location": loc,
            "figured_dimension_ids": dims,
        }
        if fam == "floor_finish_area":
            code, sem = ("VINYL", "VINYL") if finish_sys == "Vinyl" else ("TILES", "TILED")
            sem_key = f"floor_finish_area:{ent}:{code}:{sem}"
            meta["canonical_floor_id"] = ent
            meta["finish_code"] = code
            meta["semantic_finish"] = sem
            meta["element"] = "Floor finish area"
        else:
            sem_key = f"{fam}:{ent}"
        qty = QuantityEvidence(
            quantity_id=qid,
            family=fam,
            semantic_key=sem_key,
            value=val,
            unit="m2",
            input_entity_ids=(ent,),
            evidence_ids=(f"ev_{idx}",),
            authority="documented_dimension",
            status="firm",
            confidence=1.0,
            metadata=meta,
        )
        trace = CommercialTakeoffSourceTrace(
            workspace_id=1,
            project_id=TL_PROJECT,
            document_id="doc_tl",
            revision_id="rev_tl",
            current_revision_id="rev_tl",
            source_sha256=TL_SHA,
            source_page="1",
            viewport_id="vp_tl",
            canonical_entity_ids=(ent,),
            evidence_ids=(f"ev_{idx}",),
            metadata={"snapshot_id": "snap_tl"},
        )
        auth = CommercialMeasurementAuthority(
            method="figured_dimension", figured_dimension_ids=dims
        )
        row = quantity_evidence_to_takeoff_output_row(qty, trace=trace, authority=auth)
        assert row is not None
        quantities.append(qty)
        traces[qid] = trace
        rows.append(row)

    sealed = seal_source_closed_run(
        quantities, project_id=TL_PROJECT, traces_by_quantity_id=traces
    )
    ok_res = ThreeLaurelCombinedSourceCustomerResult(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
        reason_codes=("ok",),
        sealed_run=sealed,
        customer_rows=tuple(rows),
        family_counts=(3, 4, 8, 7),
    )
    audit = audit_three_laurel_wet_dry_surface_integration(ok_res)
    assert audit.status == "WET_DRY_INTEGRATION_VERIFIED"
    assert audit.bijection_verified is True
    assert audit.total_rows == 22
    assert (
        audit.dry_vinyl_floor_count,
        audit.wet_tiled_floor_count,
        audit.wet_wall_tile_count,
        audit.ceiling_lining_count,
    ) == (3, 4, 8, 7)

    # Tampered row (unclassified finish_system) abstains
    tampered_rows = list(rows)
    tampered_rows[0] = dict(rows[0], finish_system="Unknown")
    tampered = replace(ok_res, customer_rows=tuple(tampered_rows))
    bad_audit = audit_three_laurel_wet_dry_surface_integration(tampered)
    assert bad_audit.status == "ABSTAINED"
    assert bad_audit.bijection_verified is False


def test_three_laurel_private_original_22_wet_dry_integration_verified():
    from tests.original_source_3laurel import require_original_3laurel

    candidate = require_original_3laurel()
    receipt = verify_original_three_laurel_wet_dry_surfaces(candidate)
    assert receipt.status == "WET_DRY_INTEGRATION_VERIFIED"
    assert receipt.bijection_verified is True
    assert receipt.total_rows == 22
    assert (
        receipt.dry_vinyl_floor_count,
        receipt.wet_tiled_floor_count,
        receipt.wet_wall_tile_count,
        receipt.ceiling_lining_count,
    ) == (3, 4, 8, 7)
    assert receipt.dry_vinyl_floor_area_m2 > 0
    assert receipt.wet_tiled_floor_area_m2 > 0
    assert receipt.wet_wall_tile_area_m2 > 0
    assert receipt.ceiling_lining_area_m2 > 0
