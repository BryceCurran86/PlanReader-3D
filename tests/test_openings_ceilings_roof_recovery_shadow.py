"""Comprehensive AGENTS.md test matrix for Batch C shadow contracts (Tasks 11–12, 14–15, 17–18)."""

from __future__ import annotations

import copy
import math
from pathlib import Path

from pb_migration_contracts import EvidenceResolutionStatus
from pb_openings_ceilings_roof_recovery_shadow import (
    BuildingViewScope,
    CeilingFinishCalloutEvidence,
    CeilingHeightWitnessEvidence,
    GlazingOpeningEvidence,
    GrossWallElevationEvidence,
    HostWallSegmentEvidence,
    OpeningFrameEvidence,
    RoofElevationPitchWitness,
    RoofPlanePlanEvidence,
    RoomCeilingZoneEvidence,
    authenticate_roof_geometry_shadow,
    recover_ceiling_height_and_finish_occurrences_shadow,
    recover_glazing_and_wall_deductions_shadow,
    recover_opening_host_and_frame_authority_shadow,
)

_SHA_A = "a" * 64
_SHA_B = "b" * 64


def _scope(page_id: str = "page-1", viewport_id: str = "vp-1", sha: str = _SHA_A) -> BuildingViewScope:
    return BuildingViewScope(
        document_id="doc-synth-c",
        revision_id="rev-1",
        source_sha256=sha,
        page_id=page_id,
        viewport_id=viewport_id,
    )


# ---------------------------------------------------------------------------
# Tasks 11 & 14: Door/window host identities & external frame authority
# ---------------------------------------------------------------------------


def test_tasks11_14_opening_host_and_external_frame_authority_positive():
    scope = _scope()
    walls = [
        HostWallSegmentEvidence("w_ext_n", (0.0, 0.0), (400.0, 0.0), 10.0, True, ("ev_wn",)),
        HostWallSegmentEvidence("w_int_1", (150.0, 0.0), (150.0, 200.0), 6.0, False, ("ev_wi1",)),
    ]
    openings = [
        OpeningFrameEvidence("win_01", "window", (40.0, 0.0), (120.0, 0.0), 10.0, "W01", ("ev_op1",)),
        OpeningFrameEvidence("door_01", "door", (150.0, 60.0), (150.0, 100.0), 6.0, "D01", ("ev_op2",)),
    ]
    res = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=walls, openings=openings)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    by_id = {h.opening_id: h for h in res.hosted_openings}
    assert by_id["win_01"].host_wall_id == "w_ext_n"
    assert by_id["win_01"].is_external_host is True
    assert math.isclose(by_id["win_01"].opening_width_pt, 80.0)
    assert by_id["door_01"].host_wall_id == "w_int_1"
    assert by_id["door_01"].is_external_host is False


def test_tasks11_14_opening_host_abstains_and_conflicts():
    scope = _scope()
    w_ext = HostWallSegmentEvidence("w_ext", (0.0, 0.0), (200.0, 0.0), 10.0, True, ("ev_w",))

    # Floating / unhosted opening -> ABSTAINED.
    floating = OpeningFrameEvidence("win_f", "window", (40.0, 50.0), (100.0, 50.0), 10.0, "WF", ("ev_f",))
    res_f = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=[w_ext], openings=[floating])
    assert res_f.status is EvidenceResolutionStatus.ABSTAINED
    assert "opening_unhosted_or_overhanging_wall" in res_f.reason_codes

    # Overlapping openings on same host wall -> CONFLICT.
    op_a = OpeningFrameEvidence("op_a", "window", (40.0, 0.0), (100.0, 0.0), 10.0, "W1", ("e1",))
    op_b = OpeningFrameEvidence("op_b", "window", (90.0, 0.0), (140.0, 0.0), 10.0, "W2", ("e2",))
    res_ov = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=[w_ext], openings=[op_a, op_b])
    assert res_ov.status is EvidenceResolutionStatus.CONFLICT
    assert "overlapping_openings_on_host_wall" in res_ov.reason_codes

    # External frame depth wildly exceeding wall thickness -> CONFLICT.
    bad_frame = OpeningFrameEvidence("op_bad", "window", (40.0, 0.0), (100.0, 0.0), 30.0, "W3", ("e3",))
    res_bf = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=[w_ext], openings=[bad_frame])
    assert res_bf.status is EvidenceResolutionStatus.CONFLICT
    assert "external_opening_frame_depth_exceeds_host_wall" in res_bf.reason_codes


# ---------------------------------------------------------------------------
# Tasks 12 & 15: Ceiling heights, materials & independent occurrences
# ---------------------------------------------------------------------------


def test_tasks12_15_ceiling_heights_and_independent_occurrences_positive():
    scope = _scope()
    zones = [
        RoomCeilingZoneEvidence("z_living", "LIVING", 32.5, "poly_liv"),
        RoomCeilingZoneEvidence("z_bath", "BATH", 7.2, "poly_bath"),
        RoomCeilingZoneEvidence("z_alfresco", "ALFRESCO", 14.0, "poly_alf"),
    ]
    heights = [
        CeilingHeightWitnessEvidence("hw1", "z_living", 2700.0, "sec-a", "fig_h1"),
        CeilingHeightWitnessEvidence("hw2", "z_bath", 2400.0, "sec-a", "fig_h2"),
        CeilingHeightWitnessEvidence("hw3", "z_alfresco", 2700.0, "elev-n", "fig_h3"),
    ]
    callouts = [
        CeilingFinishCalloutEvidence("fc1", "z_living", "PLB-10", "INTERNAL_DRY", ("ev1",)),
        CeilingFinishCalloutEvidence("fc2", "z_bath", "WR-PLB-10", "WET_AREA", ("ev2",)),
        CeilingFinishCalloutEvidence("fc3", "z_alfresco", "FC-6", "EXTERNAL_LINING", ("ev3",)),
    ]
    res = recover_ceiling_height_and_finish_occurrences_shadow(
        scope=scope,
        zones=zones,
        height_witnesses=heights,
        finish_callouts=callouts,
    )
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert len(res.occurrences) == 3
    by_mat = dict(res.area_m2_by_material)
    assert math.isclose(by_mat["PLB-10"], 32.5)
    assert math.isclose(by_mat["WR-PLB-10"], 7.2)
    assert math.isclose(by_mat["FC-6"], 14.0)


def test_tasks12_15_ceiling_abstains_missing_height_and_conflicts_disagreement():
    scope = _scope()
    zones = [RoomCeilingZoneEvidence("z1", "BED1", 12.0, "poly_b1")]
    callouts = [CeilingFinishCalloutEvidence("fc1", "z1", "PLB-10", "INTERNAL_DRY", ("ev1",))]

    # Missing height witness -> ABSTAINED.
    res_miss = recover_ceiling_height_and_finish_occurrences_shadow(
        scope=scope, zones=zones, height_witnesses=[], finish_callouts=callouts
    )
    assert res_miss.status is EvidenceResolutionStatus.ABSTAINED
    assert "missing_source_backed_ceiling_height" in res_miss.reason_codes

    # Conflicting heights (2400 vs 2700) -> CONFLICT.
    conf_h = [
        CeilingHeightWitnessEvidence("hw1", "z1", 2400.0, "sec-a", "f1"),
        CeilingHeightWitnessEvidence("hw2", "z1", 2700.0, "sec-b", "f2"),
    ]
    res_ch = recover_ceiling_height_and_finish_occurrences_shadow(
        scope=scope, zones=zones, height_witnesses=conf_h, finish_callouts=callouts
    )
    assert res_ch.status is EvidenceResolutionStatus.CONFLICT
    assert "conflicting_ceiling_height_witnesses" in res_ch.reason_codes


# ---------------------------------------------------------------------------
# Task 17: Roof geometry authentication
# ---------------------------------------------------------------------------


def test_task17_roof_geometry_authentication_positive_and_conflicts():
    plan_scope = _scope(page_id="page-roof", viewport_id="vp-roof")
    elev_scope = _scope(page_id="page-elev", viewport_id="vp-elev-n")

    planes = [
        RoofPlanePlanEvidence("rp_north", 80.0, 22.5, 12.0, 12.0, ("ev_rp1",)),
        RoofPlanePlanEvidence("rp_south", 80.0, 22.5, 12.0, 12.0, ("ev_rp2",)),
    ]
    witnesses = [
        RoofElevationPitchWitness("rw1", "rp_north", 22.5, 5200.0, 2700.0, ("ev_rw1",)),
        RoofElevationPitchWitness("rw2", "rp_south", 22.5, 5200.0, 2700.0, ("ev_rw2",)),
    ]
    res = authenticate_roof_geometry_shadow(
        plan_scope=plan_scope,
        elevation_scope=elev_scope,
        roof_planes=planes,
        elevation_witnesses=witnesses,
    )
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    expected_sloped = 2.0 * (80.0 / math.cos(math.radians(22.5)))
    assert math.isclose(res.total_sloped_area_m2 or 0.0, expected_sloped, rel_tol=1e-5)

    # Pitch disagreement -> CONFLICT.
    bad_w = [
        RoofElevationPitchWitness("rw1", "rp_north", 30.0, 5600.0, 2700.0, ("ev_rw1",)),
        RoofElevationPitchWitness("rw2", "rp_south", 22.5, 5200.0, 2700.0, ("ev_rw2",)),
    ]
    res_bad = authenticate_roof_geometry_shadow(
        plan_scope=plan_scope, elevation_scope=elev_scope, roof_planes=planes, elevation_witnesses=bad_w
    )
    assert res_bad.status is EvidenceResolutionStatus.CONFLICT
    assert "conflicting_roof_pitch_between_plan_and_elevation" in res_bad.reason_codes

    # Missing elevation witness -> ABSTAINED.
    res_miss = authenticate_roof_geometry_shadow(
        plan_scope=plan_scope, elevation_scope=elev_scope, roof_planes=planes, elevation_witnesses=[witnesses[0]]
    )
    assert res_miss.status is EvidenceResolutionStatus.ABSTAINED
    assert "uncorroborated_roof_plane_missing_elevation_witness" in res_miss.reason_codes


# ---------------------------------------------------------------------------
# Task 18: Glazing dimensions and wall deductions
# ---------------------------------------------------------------------------


def test_task18_glazing_dimensions_and_wall_deductions_conservation():
    scope = _scope()
    walls = [GrossWallElevationEvidence("w_north", 10.0, 2.7, True, ("ev_wn",))]
    openings = [
        GlazingOpeningEvidence("w01", "w_north", 2000.0, 1500.0, 50.0, "DOUBLE_GLAZED", ("ev_w01",)),
        GlazingOpeningEvidence("sd01", "w_north", 3000.0, 2100.0, 60.0, "TOUGHENED_SLIDING", ("ev_sd01",)),
    ]
    res = recover_glazing_and_wall_deductions_shadow(scope=scope, walls=walls, glazing_openings=openings)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    # Gross wall = 27.0 m2; deductions = 3.0 + 6.3 = 9.3 m2; net = 17.7 m2.
    wd = res.wall_deductions[0]
    assert math.isclose(wd.gross_wall_area_m2, 27.0)
    assert math.isclose(wd.opening_deduction_area_m2, 9.3)
    assert math.isclose(wd.net_wall_area_m2, 17.7)
    assert math.isclose(wd.net_wall_area_m2 + wd.opening_deduction_area_m2, wd.gross_wall_area_m2)

    for gq in res.glazing_quantities:
        assert math.isclose(gq.clear_glazing_area_m2 + gq.frame_area_m2, gq.gross_opening_area_m2)

    # Opening wider than host wall -> CONFLICT.
    oversized = [GlazingOpeningEvidence("w_big", "w_north", 12000.0, 1500.0, 50.0, "DG", ("ev_b",))]
    res_ov = recover_glazing_and_wall_deductions_shadow(scope=scope, walls=walls, glazing_openings=oversized)
    assert res_ov.status is EvidenceResolutionStatus.CONFLICT
    assert "glazing_opening_exceeds_host_wall_bounds" in res_ov.reason_codes


# ---------------------------------------------------------------------------
# Metamorphic, order invariance, replay, no-mutation, no-shortcut checks
# ---------------------------------------------------------------------------


def test_metamorphic_order_invariance_no_mutation_and_no_project_shortcuts():
    scope = _scope()
    walls = [HostWallSegmentEvidence("w1", (0.0, 0.0), (300.0, 0.0), 10.0, True, ("e1",))]
    openings = [
        OpeningFrameEvidence("op1", "window", (20.0, 0.0), (80.0, 0.0), 10.0, "W1", ("eo1",)),
        OpeningFrameEvidence("op2", "door", (140.0, 0.0), (200.0, 0.0), 10.0, "D1", ("eo2",)),
    ]
    snap_w = copy.deepcopy(walls)
    snap_o = copy.deepcopy(openings)
    r1 = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=walls, openings=openings)
    r2 = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=walls, openings=list(reversed(openings)))
    assert r1 == r2
    assert walls == snap_w and openings == snap_o

    # Translation + rotation + uniform scale equivariance for opening host binding.
    theta, scale, tx, ty = 0.72, 2.0, 120.0, -45.0
    c, s = math.cos(theta), math.sin(theta)

    def _xform(pt: tuple[float, float]) -> tuple[float, float]:
        x, y = pt[0] * scale, pt[1] * scale
        return (c * x - s * y + tx, s * x + c * y + ty)

    xw = [HostWallSegmentEvidence(w.wall_id, _xform(w.start_pt), _xform(w.end_pt), w.thickness_pt * scale, w.is_external, w.source_evidence_ids) for w in walls]
    xo = [OpeningFrameEvidence(o.opening_id, o.kind, _xform(o.jamb_a_pt), _xform(o.jamb_b_pt), o.frame_depth_pt * scale, o.tag_text, o.source_evidence_ids) for o in openings]
    rx = recover_opening_host_and_frame_authority_shadow(scope=scope, host_walls=xw, openings=xo)
    assert rx.status is EvidenceResolutionStatus.CANDIDATE
    assert [h.host_wall_id for h in rx.hosted_openings] == [h.host_wall_id for h in r1.hosted_openings]
    assert math.isclose(rx.hosted_openings[0].opening_width_pt, r1.hosted_openings[0].opening_width_pt * scale, rel_tol=1e-5)

    src = Path(__file__).resolve().parents[1].joinpath("pb_openings_ceilings_roof_recovery_shadow.py").read_text("utf-8").lower()
    for forbidden in ("q5446", "acacia", "lot16", "maryborough", "3laurel", "frozen_holdout"):
        assert forbidden not in src
