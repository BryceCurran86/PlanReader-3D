from __future__ import annotations

from pathlib import Path

from pb_vr_lighting_pbr_lod_optimizer import (
    calibrate_pbr_material_profile,
    compute_directional_gi_irradiance,
    optimize_furniture_asset_batches,
    place_room_reflection_probes,
    select_distance_lod_tier,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag56_ag57_ag58_gi_probes_and_pbr_calibration() -> None:
    # AG56: directional GI irradiance increases with higher albedo and multi-bounce
    gi = compute_directional_gi_irradiance(
        sun_elevation_deg=45.0,
        window_aperture_area_m2=4.0,
        room_floor_area_m2=16.0,
        surface_albedo=0.70,
        bounce_count=3,
    )
    assert gi.direct_lux > 0.0
    assert gi.indirect_bounce_lux > 0.0
    assert gi.total_illuminance_lux > gi.direct_lux
    assert 0.0 < gi.ambient_fill_ratio < 1.0

    # AG57: room reflection probes centered with parallax bounds
    probes = place_room_reflection_probes(
        [
            {"id": "ROOM_A", "polygon": [(0, 0), (4, 0), (4, 3), (0, 3)], "ceiling_height_m": 2.7},
            {"id": "ROOM_B", "polygon": [(4, 0), (8, 0), (8, 3), (4, 3)], "ceiling_height_m": 2.4},
        ]
    )
    assert len(probes) == 2
    assert probes[0].position_xyz == (2.0, 1.5, 1.485)
    assert probes[1].box_min_xyz == (4.0, 0.0, 0.0)
    assert probes[1].box_max_xyz == (8.0, 3.0, 2.4)

    # AG58: PBR material detail calibration
    glass = calibrate_pbr_material_profile("glass")
    metal = calibrate_pbr_material_profile("brushed_metal")
    timber = calibrate_pbr_material_profile("timber")
    assert glass.roughness < 0.1
    assert metal.metalness > 0.85
    assert timber.uv_tile_size_m == (1.8, 0.9)


def test_ag59_ag60_instancing_triangle_budget_and_distance_lod() -> None:
    # AG59: GPU instancing collapses draw calls and enforces triangle budget
    assets = [{"id": f"chair_{i}", "asset_key": "dining_chair", "triangles": 4000} for i in range(20)]
    assets += [{"id": "table_1", "asset_key": "dining_table", "triangles": 10000}]
    report = optimize_furniture_asset_batches(assets, triangle_budget=50000)
    assert report.original_draw_calls == 21
    assert report.optimized_draw_calls == 2
    assert report.within_budget is True
    assert report.total_triangles <= 50000
    assert len(report.decimated_asset_keys) == 2

    # AG60: distance-based LOD tiers and culling
    assert select_distance_lod_tier(2.0, object_radius_m=0.8).lod_tier == "LOD0"
    assert select_distance_lod_tier(8.0, object_radius_m=0.8).lod_tier == "LOD1"
    assert select_distance_lod_tier(15.0, object_radius_m=0.8).lod_tier == "LOD2"
    assert select_distance_lod_tier(25.0, object_radius_m=0.8).lod_tier == "LOD3"
    culled = select_distance_lod_tier(40.0, object_radius_m=0.8, cull_distance_m=35.0)
    assert culled.lod_tier == "CULLED"
    assert culled.cull is True


def test_ag56_ag60_zero_job_specific_rules() -> None:
    module_path = Path("pb_vr_lighting_pbr_lod_optimizer.py")
    assert audit_shared_source(module_path.read_text(encoding="utf-8"), filename=str(module_path)) == ()
