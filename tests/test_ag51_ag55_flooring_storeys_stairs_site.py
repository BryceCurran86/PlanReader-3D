from __future__ import annotations

from pathlib import Path

from pb_vr_flooring_storeys_stairs_site import (
    batch_floor_finish_regions,
    build_inter_storey_stair_connection,
    solve_driveway_and_fence_layout,
    stack_building_storeys,
    triangulate_immersive_floor_polygon,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag51_ag52_polygon_flooring_and_multi_finish_batching() -> None:
    # AG51: 10m x 8m floor with 3m x 1m interior stairwell void -> net 77 m2
    outer = [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)]
    void = [(3.0, 3.0), (6.0, 3.0), (6.0, 4.0), (3.0, 4.0)]
    mesh = triangulate_immersive_floor_polygon(outer, holes=[void])
    assert mesh.hole_count == 1
    assert mesh.expected_net_area_m2 == 77.0
    assert mesh.area_conserved is True
    assert len(mesh.triangles) >= 8

    # AG52: disjoint multi-finish batching + overlap veto
    report = batch_floor_finish_regions(
        [
            {"id": "R1", "finish_code": "TIMBER", "polygon": [(0, 0), (4, 0), (4, 3), (0, 3)]},
            {"id": "R2", "finish_code": "TILE", "polygon": [(4, 0), (7, 0), (7, 3), (4, 3)]},
            {"id": "R3", "finish_code": "TIMBER", "polygon": [(0, 3), (4, 3), (4, 6), (0, 6)]},
            {"id": "R_OVERLAP", "finish_code": "CARPET", "polygon": [(1, 1), (3, 1), (3, 2), (1, 2)]},
        ]
    )
    assert report.disjoint_ok is False
    assert report.overlapping_region_pairs == (("R1", "R_OVERLAP"),)
    by_code = {b.finish_code: b for b in report.batches}
    assert by_code["TIMBER"].total_area_m2 == 24.0
    assert by_code["TILE"].total_area_m2 == 9.0
    assert report.total_batched_area_m2 == 33.0


def test_ag53_ag54_ag55_storeys_stairs_and_site_layout() -> None:
    # AG53: 2-storey elevation stacking
    levels = stack_building_storeys(
        [
            {"name": "Ground", "clear_ceiling_height_m": 2.7, "inter_storey_slab_m": 0.3},
            {"name": "First", "clear_ceiling_height_m": 2.4, "inter_storey_slab_m": 0.25},
        ],
        base_datum_z_m=0.0,
    )
    assert len(levels) == 2
    assert levels[0].finished_floor_z_m == 0.0
    assert levels[0].floor_to_floor_m == 3.0
    assert levels[1].finished_floor_z_m == 3.0
    assert levels[1].ceiling_z_m == 5.4

    # AG54: NCC-compliant stair flight & stairwell void cutout
    stair = build_inter_storey_stair_connection(
        levels[0].floor_to_floor_m,
        origin_xy=(2.0, 2.0),
        flight_width_m=1.0,
    )
    assert stair.ncc_compliant is True
    assert stair.riser_count == 17
    assert len(stair.upper_slab_void_polygon) == 4

    # AG55: driveway & perimeter fence excluding driveway crossing
    site = solve_driveway_and_fence_layout(
        15.0,
        30.0,
        driveway_x_start_m=1.0,
        driveway_width_m=4.5,
        front_setback_m=6.0,
    )
    assert site.setbacks_compliant is True
    assert site.driveway_area_m2 == 27.0
    # Total perimeter = 90m minus 4.5m driveway crossing = 85.5m
    assert site.total_fence_length_m == 85.5


def test_ag51_ag55_zero_job_specific_rules() -> None:
    module_path = Path("pb_vr_flooring_storeys_stairs_site.py")
    assert audit_shared_source(module_path.read_text(encoding="utf-8"), filename=str(module_path)) == ()
