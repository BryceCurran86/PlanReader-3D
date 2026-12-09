"""Tests for PR H: H36-H45 & H50 editable construction geometry, fitting relocation, and live costing."""
from __future__ import annotations

from pathlib import Path

import pytest

from pb_vr_editable_construction_recalc_engine import (
    EditableBuildingDraft,
    EditableInternalWall,
    GeometryEditCommand,
    HostedServiceFitting,
    apply_batch_geometry_edits,
    compare_design_alternative_costing,
    recalculate_construction_quantities,
)
from tools import audit_no_job_specific_shared_rules as shared_audit


def _l_shaped_draft() -> EditableBuildingDraft:
    # L-shape: 10m x 6m bottom + 4m x 4m top-left = 76 m²
    ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 6.0), (4.0, 6.0), (4.0, 10.0), (0.0, 10.0))
    int_w = EditableInternalWall("int_1", (4.0, 0.0), (4.0, 6.0), 0.09)
    fittings = (
        HostedServiceFitting("gpo_1", "electrical", "gpo", "ext_wall_0", 5.0, 0.30, preserve_ratio=True, wall_ratio_u=0.5),
        HostedServiceFitting("basin_1", "plumbing", "basin_point", "int_1", 2.0, 0.85),
    )
    return EditableBuildingDraft(
        draft_id="draft_base",
        footprint_ring_m=ring,
        internal_walls=(int_w,),
        hosted_fittings=fittings,
        wall_height_m=2.7,
        roof_pitch_deg=22.5,
        eave_overhang_m=0.45,
    )


def test_irregular_footprint_edit_recalculates_floor_ceiling_roof_fascia_trusses_and_relocates_fittings():
    base = _l_shaped_draft()
    q0 = recalculate_construction_quantities(base)
    assert q0.floor_net_area_m2 == pytest.approx(76.0)
    assert q0.ceiling_net_area_m2 == pytest.approx(76.0)
    assert q0.roof_sloped_area_m2 > q0.roof_plan_area_m2 > q0.floor_net_area_m2
    assert q0.fascia_linear_m == pytest.approx(q0.gutter_linear_m)
    assert q0.wall_stud_count_ea > 0 and q0.roof_truss_count_ea > 0
    assert q0.fitting_conflict_count == 0

    # Batch edit: push right-hand wall (ext_wall_1) outward by +2.0m, move internal wall +1.0m X, steeper roof 30 deg
    alt = apply_batch_geometry_edits(
        base,
        (
            GeometryEditCommand("offset_footprint_edge", 1, offset_m=2.0),
            GeometryEditCommand("move_internal_wall", "int_1", dx_m=1.0, dy_m=0.0),
            GeometryEditCommand("set_roof_params", "roof", roof_pitch_deg=30.0),
        ),
    )
    q1 = recalculate_construction_quantities(alt)
    # Adding 2m x 6m to right wing increases net floor & ceiling area from 76 -> 88 m²
    assert q1.floor_net_area_m2 == pytest.approx(88.0, abs=1e-3)
    assert q1.ceiling_net_area_m2 == pytest.approx(88.0, abs=1e-3)
    assert q1.roof_sloped_area_m2 > q0.roof_sloped_area_m2
    assert q1.fascia_linear_m > q0.fascia_linear_m

    # Verify automatic relocation of electrical GPO (midpoint of ext_wall_0 now 12m -> x=6.0m) & plumbing basin (x=5.0m)
    by_fit = {f.fitting_id: f for f in q1.relocated_fittings}
    assert by_fit["gpo_1"].world_xyz_m == pytest.approx((6.0, 0.0, 0.30))
    assert by_fit["basin_1"].world_xyz_m == pytest.approx((5.0, 2.0, 0.85))
    assert q1.fitting_conflict_count == 0

    # Design-alternative live costing comparison
    rates = {
        "floor_net_area_m2": 120.0,
        "ceiling_net_area_m2": 65.0,
        "roof_sloped_area_m2": 95.0,
        "fascia_linear_m": 45.0,
        "gutter_linear_m": 38.0,
        "roof_truss_count_ea": 420.0,
    }
    cost = compare_design_alternative_costing(base, alt, ratebook=rates)
    assert cost["total_delta_cost"] > 0.0
    assert cost["original_sealed_rows_untouched"] is True
    assert cost["commercial_authority_preserved"] is True


def test_self_intersecting_edit_fails_closed_and_wall_shrink_flags_fitting_conflict():
    base = _l_shaped_draft()
    # Pulling vertex 1 (10, 0) across to (2, 12) crosses the L-shape edges -> self-intersecting ValueError
    with pytest.raises(ValueError, match="self-intersecting"):
        apply_batch_geometry_edits(base, (GeometryEditCommand("move_footprint_vertex", 1, dx_m=-8.0, dy_m=12.0),))

    # Fitting placed at 5.95m on a 6.0m wall triggers clearance conflict (<0.15m)
    tight = EditableBuildingDraft(
        draft_id="tight",
        footprint_ring_m=((0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)),
        hosted_fittings=(HostedServiceFitting("gpo_edge", "electrical", "gpo", "ext_wall_0", 5.95, 0.3),),
    )
    q = recalculate_construction_quantities(tight)
    assert q.fitting_conflict_count == 1
    assert q.relocated_fittings[0].relocation_conflict is True


def test_pr_h_module_has_zero_job_specific_rules():
    p = Path("pb_vr_editable_construction_recalc_engine.py")
    assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=str(p)) == ()
