from __future__ import annotations

from pathlib import Path

from pb_universal_opening_swing_and_net_wall_face import (
    bind_local_figured_opening_width,
    calculate_authenticated_net_wall_face,
    classify_slider_or_open_passage,
    resolve_native_door_swing,
    validate_dimension_chain_endpoints,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag41_ag42_native_swing_and_slider_passage_classification() -> None:
    # AG41: source-verified inward left-hinged door
    verified = resolve_native_door_swing(
        {
            "id": "D1",
            "start": (0.0, 0.0),
            "end": (0.82, 0.0),
            "inward_normal": (0.0, 1.0),
            "source_swing_arc": {
                "hinge": (0.0, 0.0),
                "leaf_tip": (0.0, 0.82),
                "sweep_deg": 90.0,
            },
        }
    )
    assert verified.swing_source_verified is True
    assert verified.render_swing_arc is True
    assert verified.hinge_side == "left"
    assert verified.swing_direction == "inward"

    # AG41: missing arc must NOT invent a swing arc
    missing = resolve_native_door_swing(
        {"id": "D2", "start": (0.0, 0.0), "end": (0.82, 0.0)}
    )
    assert missing.swing_source_verified is False
    assert missing.render_swing_arc is False

    # AG42: cavity slider & open passage reject fabricated swing arcs
    cavity = classify_slider_or_open_passage(
        {"id": "CSD1", "kind": "cavity_slider", "has_cavity_pocket": True, "render_swing_arc": True}
    )
    assert cavity.classification == "cavity_slider"
    assert cavity.has_swing_arc is False
    assert cavity.pocket_required is True
    assert cavity.fabricated_swing_rejected is True

    passage = classify_slider_or_open_passage(
        {"id": "OP1", "kind": "open_passage", "has_door_leaf": False, "render_swing_arc": True}
    )
    assert passage.classification == "open_passage"
    assert passage.has_swing_arc is False
    assert passage.fabricated_swing_rejected is True

    robe = classify_slider_or_open_passage(
        {"id": "R1", "kind": "robe", "has_parallel_tracks": True}
    )
    assert robe.classification == "robe_slider"
    assert robe.has_hinge is False


def test_ag43_ag44_ag45_figured_widths_dim_chains_and_net_wall_face() -> None:
    # AG43: bind local figured opening width without overwriting host wall
    wall = {"id": "W1", "start": (0.0, 0.0), "end": (5.0, 0.0), "length_m": 5.0, "height_m": 2.4}
    opening = {"id": "D1", "start": (1.0, 0.0), "end": (1.80, 0.0)}
    callouts = [
        {"id": "C_OVERALL", "scope": "overall", "position": (1.4, 0.1), "value_mm": 5000},
        {"id": "C_DOOR", "scope": "opening", "position": (1.4, 0.2), "value_mm": 820},
    ]
    binding = bind_local_figured_opening_width(opening, wall, callouts)
    assert binding.bound_from_figured is True
    assert binding.bound_width_m == 0.82
    assert binding.source_callout_id == "C_DOOR"
    assert binding.host_wall_preserved is True

    # AG44: valid parallel chains vs conflicting parallel chains & broken endpoint
    valid_audit = validate_dimension_chain_endpoints(
        {
            "inner": [
                {"start": (0.0, 0.0), "end": (2.0, 0.0), "value_mm": 2000},
                {"start": (2.0, 0.0), "end": (5.0, 0.0), "value_mm": 3000},
            ],
            "outer": [
                {"start": (0.0, -0.5), "end": (5.0, -0.5), "value_mm": 5000},
            ],
        }
    )
    assert valid_audit.status == "valid"

    conflict_audit = validate_dimension_chain_endpoints(
        {
            "inner": [
                {"start": (0.0, 0.0), "end": (2.0, 0.0), "value_mm": 2000},
                {"start": (2.0, 0.0), "end": (5.0, 0.0), "value_mm": 3100},
            ],
            "outer": [
                {"start": (0.0, -0.5), "end": (5.0, -0.5), "value_mm": 5000},
            ],
        }
    )
    assert conflict_audit.status == "abstain_conflict"
    assert len(conflict_audit.conflicting_pairs) == 1

    broken_audit = validate_dimension_chain_endpoints(
        {
            "inner": [
                {"start": (0.0, 0.0), "end": (2.0, 0.0), "value_mm": 2000},
                {"start": (2.25, 0.0), "end": (5.0, 0.0), "value_mm": 2750},
            ]
        }
    )
    assert broken_audit.status == "broken_endpoint"

    # AG45: net wall face with overlap veto & unhosted rejection
    net = calculate_authenticated_net_wall_face(
        wall,
        [
            {"id": "D1", "host_wall_id": "W1", "offset_m": 1.0, "width_m": 0.82, "height_m": 2.04},
            {"id": "D1_DUP", "host_wall_id": "W1", "offset_m": 1.2, "width_m": 0.82, "height_m": 2.04},
            {"id": "W_WIN", "host_wall_id": "W1", "offset_m": 3.0, "width_m": 1.20, "height_m": 1.20},
            {"id": "OTHER", "host_wall_id": "W2", "offset_m": 0.5, "width_m": 1.0, "height_m": 2.0},
        ],
    )
    assert net.gross_wall_area_m2 == 12.0
    assert net.accepted_opening_ids == ("D1", "W_WIN")
    assert net.overlap_vetoed_ids == ("D1_DUP",)
    assert net.rejected_opening_ids == ("OTHER",)
    assert net.deducted_opening_area_m2 == round(0.82 * 2.04 + 1.2 * 1.2, 4)
    assert net.net_wall_area_m2 == round(12.0 - (0.82 * 2.04 + 1.2 * 1.2), 4)


def test_ag41_ag45_zero_job_specific_rules() -> None:
    module_path = Path("pb_universal_opening_swing_and_net_wall_face.py")
    assert audit_shared_source(module_path.read_text(encoding="utf-8"), filename=str(module_path)) == ()
