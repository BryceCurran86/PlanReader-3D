"""Targeted tests for Phase 5 wall finish regions and production wiring (AG46-AG49)."""
from __future__ import annotations

import math

from pb_residential_materials_measurements import compute_wall_face_finish_regions


def test_ag46_ag47_ag48_per_face_gross_net_and_disjoint_finish_regions():
    faces = [
        {
            # Bathroom internal wall: 3.0 m x 2.59 m, one 870x2100 door (duplicated to prove dedup),
            # 2.1 m high wet-area tiles on 1.5 m shower zone + remaining painted wall
            "face_id": "bath-north",
            "face_role": "internal",
            "length_m": 3.0,
            "height_m": 2.59,
            "default_finish": "painted_wall",
            "openings": [
                {"opening_id": "d1", "opening_area_m2": round(0.87 * 2.1, 4), "wall_above_head_area_m2": round(0.87 * 0.49, 4)},
                {"opening_id": "d1", "opening_area_m2": round(0.87 * 2.1, 4), "wall_above_head_area_m2": round(0.87 * 0.49, 4)},
            ],
            "finish_regions": [
                {"finish_type": "tiled_wall", "length_m": 1.5, "height_m": 2.1},
            ],
        },
        {
            # Raked external wall: 5.0 m long, sloping from 2.59 m to 3.10 m, with 1.8m x 1.2m window
            "face_id": "living-ext",
            "face_role": "external",
            "length_m": 5.0,
            "height_low_m": 2.59,
            "height_high_m": 3.10,
            "default_finish": "cladding",
            "openings": [
                {"opening_id": "w1", "opening_area_m2": round(1.8 * 1.2, 4), "wall_above_head_area_m2": round(1.8 * 0.49, 4)},
            ],
        },
        {
            # Kitchen wall with 2.4 m x 0.6 m splashback + remaining painted wall
            "face_id": "kitchen-east",
            "face_role": "internal",
            "length_m": 4.0,
            "height_m": 2.59,
            "default_finish": "painted_wall",
            "finish_regions": [
                {"finish_type": "splashback", "length_m": 2.4, "height_m": 0.6},
            ],
        },
    ]

    res = compute_wall_face_finish_regions(faces)
    assert res["status"] == "COMPUTED"
    assert res["duplicate_deductions_prevented"] is True
    assert res["quantity_authorized"] is False

    bath = res["faces"][0]
    assert math.isclose(bath["gross_wall_area_m2"], 3.0 * 2.59, abs_tol=1e-3)
    assert math.isclose(bath["opening_deduction_m2"], 0.87 * 2.1, abs_tol=1e-3)
    assert len(bath["deducted_opening_ids"]) == 1
    assert math.isclose(
        sum(r["net_area_m2"] for r in bath["finish_regions"]),
        bath["net_wall_area_m2"],
        abs_tol=1e-3,
    )

    ext = res["faces"][1]
    assert ext["profile"] == "raked"
    assert math.isclose(ext["gross_wall_area_m2"], 5.0 * ((2.59 + 3.10) / 2.0), abs_tol=1e-3)

    assert math.isclose(res["totals_by_finish_m2"]["tiled_wall"], 1.5 * 2.1, abs_tol=1e-3)
    assert math.isclose(res["totals_by_finish_m2"]["splashback"], 2.4 * 0.6, abs_tol=1e-3)
    assert math.isclose(
        sum(res["totals_by_finish_m2"].values()),
        res["total_net_wall_area_m2"],
        abs_tol=1e-2,
    )
