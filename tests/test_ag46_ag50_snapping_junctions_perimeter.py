from __future__ import annotations

from pathlib import Path

from pb_vr_interactive_snapping_and_perimeter_edit import (
    close_wall_floor_ceiling_junction_gaps,
    format_live_resize_dimensions,
    insert_perimeter_corner,
    remove_perimeter_corner,
    resolve_diamond_marker_selection,
    solve_magnetic_snap,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag46_ag47_magnetic_snap_and_closed_shell_junctions() -> None:
    # AG46: endpoint snap beats wall_face, axis_align, and grid
    snap_ep = solve_magnetic_snap(
        (2.04, 0.03),
        anchor=(0.0, 0.0),
        endpoints=[{"id": "EP1", "point": (2.0, 0.0)}],
        wall_segments=[{"id": "W1", "start": (0.0, 0.0), "end": (4.0, 0.0)}],
    )
    assert snap_ep.snap_mode == "endpoint"
    assert snap_ep.snapped_point == (2.0, 0.0)

    # AG46: wall-face snap when away from endpoint
    snap_wall = solve_magnetic_snap(
        (1.5, 0.05),
        wall_segments=[{"id": "W1", "start": (0.0, 0.0), "end": (4.0, 0.0)}],
    )
    assert snap_wall.snap_mode == "wall_face"
    assert snap_wall.snapped_point == (1.5, 0.0)

    # AG46: grid snap fallback
    snap_grid = solve_magnetic_snap((1.23, 2.48), grid_step_m=0.05)
    assert snap_grid.snap_mode == "grid"
    assert snap_grid.snapped_point == (1.25, 2.5)

    # AG47: close hairline corner, floor, and ceiling gaps
    report = close_wall_floor_ceiling_junction_gaps(
        [
            {"id": "W1", "start": (0.0, 0.0), "end": (4.0, 0.0), "base_z_m": 0.01, "top_z_m": 2.38},
            {"id": "W2", "start": (4.02, 0.01), "end": (4.0, 3.0), "base_z_m": 0.0, "top_z_m": 2.4},
        ],
        floor_elevation_m=0.0,
        ceiling_elevation_m=2.4,
    )
    assert report.watertight is True
    assert report.corner_gaps_closed >= 1
    assert report.floor_gaps_closed == 1
    assert report.ceiling_gaps_closed == 1
    assert report.closed_walls[1]["start"] == (4.0, 0.0)


def test_ag48_ag49_ag50_diamond_priority_live_resize_and_perimeter_corners() -> None:
    # AG48: diamond marker wins over closer wall or furniture hit
    pick = resolve_diamond_marker_selection(
        [
            {"id": "W1", "entity_type": "wall", "ray_distance_m": 1.2, "radial_offset_m": 0.0},
            {"id": "F1", "entity_type": "furniture", "ray_distance_m": 1.0, "radial_offset_m": 0.0},
            {"id": "M1", "entity_type": "diamond_marker", "ray_distance_m": 1.5, "radial_offset_m": 0.05},
        ]
    )
    assert pick.selected_id == "M1"
    assert pick.entity_type == "diamond_marker"
    assert "W1" in pick.prioritized_over

    # AG49: live resize metric readout & delta
    readout = format_live_resize_dimensions(3.0, 4.0, 3.5, 4.2)
    assert readout.delta_width_mm == 500
    assert readout.delta_length_mm == 200
    assert readout.area_m2 == 14.7
    assert readout.delta_area_m2 == 2.7
    assert "3500mm x 4200mm" in readout.label

    # AG50: insert and remove perimeter corners with self-intersection guard
    rect = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]
    inserted = insert_perimeter_corner(rect, 1, (5.0, 1.5))
    assert inserted.accepted is True
    assert len(inserted.vertices) == 5
    assert len(inserted.wall_segments) == 5

    # Self-intersecting insertion rejected
    bad_insert = insert_perimeter_corner(rect, 0, (2.0, 5.0))
    assert bad_insert.accepted is False
    assert bad_insert.reason == "self_intersection_rejected"

    # Remove the inserted corner cleanly
    removed = remove_perimeter_corner(inserted.vertices, 2)
    assert removed.accepted is True
    assert len(removed.vertices) == 4


def test_ag46_ag50_zero_job_specific_rules() -> None:
    module_path = Path("pb_vr_interactive_snapping_and_perimeter_edit.py")
    assert audit_shared_source(module_path.read_text(encoding="utf-8"), filename=str(module_path)) == ()
