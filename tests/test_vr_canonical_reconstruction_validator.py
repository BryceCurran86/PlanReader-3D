"""Tests for PR F: universal canonical-tracer-to-VR reconstruction validator."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_vr_canonical_reconstruction_validator import (
    VrCanonicalReconstructionReport,
    VrOpeningRecord,
    VrWallRecord,
    validate_and_sanitize_vr_reconstruction,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA = "e" * 64


def test_detects_missing_genuine_walls_and_invented_extra_walls_and_snaps_junctions():
    w1 = VrWallRecord("w1", "cw1", "exterior", (0.0, 0.0), (5.0, 0.0), 0.14, (1,))
    # Near-miss 20mm gap at (5.02, 0.0) -> snapped cleanly to (5.0, 0.0)
    w2 = VrWallRecord("w2", "cw2", "exterior", (5.02, 0.0), (5.0, 4.0), 0.14, (2,))
    w_ghost = VrWallRecord("w_ghost", None, "internal", (1.0, 1.0), (2.0, 1.0), 0.11, ())

    rep = validate_and_sanitize_vr_reconstruction(
        source_sha256=SHA,
        canonical_wall_ids=("cw1", "cw2", "cw3_missing"),
        vr_walls=(w1, w2, w_ghost),
        vr_openings=(),
    )
    assert rep.status == EvidenceResolutionStatus.ABSTAINED
    assert rep.missing_canonical_wall_ids == ("cw3_missing",)
    assert rep.invented_extra_wall_ids == ("w_ghost",)
    assert rep.wall_count_verified == 2
    assert rep.repaired_junction_count >= 1
    snapped_w1 = next(w for w in rep.sanitized_walls if w.wall_id == "w1")
    snapped_w2 = next(w for w in rep.sanitized_walls if w.wall_id == "w2")
    assert snapped_w1.end_m == pytest.approx(snapped_w2.start_m)


def test_strips_cavity_slider_swing_open_passage_swing_and_unverified_hinged_arc():
    w1 = VrWallRecord("w1", "cw1", "internal", (0.0, 0.0), (6.0, 0.0), 0.11, (10,))
    cavity_bad = VrOpeningRecord(
        "op_cav", "w1", "door", "cavity_slider", "hinged", 0.90, 0.5,
        hinge_side="left", swing_direction="inward", swing_source_verified=True, render_swing_arc=True,
    )
    passage_bad = VrOpeningRecord(
        "op_pass", "w1", "door", "internal_passage", "swing", 1.10, 2.0,
        hinge_side="right", swing_direction="outward", swing_source_verified=False, render_swing_arc=True,
    )
    unverified_swing = VrOpeningRecord(
        "op_sw_unk", "w1", "door", "internal_swing", "hinged", 0.82, 3.5,
        hinge_side=None, swing_direction=None, swing_source_verified=False, render_swing_arc=True,
    )
    verified_swing = VrOpeningRecord(
        "op_sw_ok", "w1", "door", "internal_swing", "hinged", 0.82, 4.8,
        hinge_side="left", swing_direction="inward", swing_source_verified=True, render_swing_arc=True,
    )

    rep = validate_and_sanitize_vr_reconstruction(
        source_sha256=SHA,
        canonical_wall_ids=("cw1",),
        vr_walls=(w1,),
        vr_openings=(cavity_bad, passage_bad, unverified_swing, verified_swing),
    )
    assert rep.status == EvidenceResolutionStatus.CANDIDATE
    by_id = {o.opening_id: o for o in rep.sanitized_openings}

    assert by_id["op_cav"].door_mechanism == "cavity"
    assert by_id["op_cav"].render_swing_arc is False
    assert by_id["op_cav"].swing_direction is None

    assert by_id["op_pass"].opening_kind == "passage"
    assert by_id["op_pass"].door_mechanism is None
    assert by_id["op_pass"].render_swing_arc is False

    assert by_id["op_sw_unk"].render_swing_arc is False
    assert by_id["op_sw_ok"].render_swing_arc is True

    with pytest.raises(TypeError, match="producer-owned"):
        VrCanonicalReconstructionReport(
            receipt_id="forged",
            source_sha256=SHA,
            status=EvidenceResolutionStatus.CANDIDATE,
            wall_count_in=0,
            wall_count_verified=0,
            opening_count_in=0,
            opening_count_verified=0,
            missing_canonical_wall_ids=(),
            invented_extra_wall_ids=(),
            repaired_junction_count=0,
            sanitized_walls=(),
            sanitized_openings=(),
            issues=(),
        )


def test_vr_validator_has_zero_job_specific_rules():
    p = Path("pb_vr_canonical_reconstruction_validator.py")
    assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=str(p)) == ()


def test_live_three_laurel_vr_openings_preserve_cavity_sliders_without_hinged_arcs():
    from tests.original_source_3laurel import require_original_3laurel
    from pb_vr_source_plan_scene_builder import discover_all_floor_plan_pages, extract_source_plan_geometry

    pdf = require_original_3laurel()
    pages = discover_all_floor_plan_pages(pdf)
    assert pages
    geom = extract_source_plan_geometry(pdf, page_index=pages[0].page_index)
    walls = tuple(
        VrWallRecord(
            wall_id=w.wall_id,
            canonical_wall_id=w.wall_id,
            role=w.role,
            start_m=w.start_m,
            end_m=w.end_m,
            thickness_m=w.thickness_m,
            native_path_ids=w.native_path_ids,
        )
        for w in geom.walls
    )
    # Verify zero cavity sliders are misclassified as hinged
    cavity_ops = [o for o in geom.openings if o.family == "cavity_slider"]
    assert all(o.door_mechanism == "cavity" for o in cavity_ops)
    rep = validate_and_sanitize_vr_reconstruction(
        source_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
        canonical_wall_ids=tuple(w.wall_id for w in walls),
        vr_walls=walls,
        vr_openings=(),
    )
    assert rep.missing_canonical_wall_ids == ()
    assert rep.invented_extra_wall_ids == ()
