from shapely.geometry import box
from pb_dimension_wall_position_review import propose_stage_wall_positions


def stage():
    return {"status": "CANDIDATE", "scale": {"status": "CONSENSUS", "mm_per_pt": 10},
            "figures": [{"observation_id": "d", "endpoints": [[0, 0], [100, 0]],
                         "value_mm": 1010}],
            "reference_lines": [
                {"status": "FACE_BOUND", "observation_ids": ["d"], "bound_strip_keys": ["a"],
                 "direction": [0, 1], "point": [0, 0], "line_id": "r1", "outer_bound": True},
                {"status": "FACE_BOUND", "observation_ids": ["d"], "bound_strip_keys": ["b"],
                 "direction": [0, 1], "point": [100, 0], "line_id": "r2"}]}


def test_native_review_returns_translation_without_mutating_geometry():
    strips = {"a": box(0, 0, 9, 200), "b": box(100, 0, 109, 200)}
    out = propose_stage_wall_positions(stage(), strips)
    assert out["translations_mm"] == {"a": 0, "b": 10}
    assert out["corrected_positions_mm"]["b"] == (1010, 1100)
    assert strips["b"].bounds == (100, 0, 109, 200)
    assert out["diagnostic_only"] and not out["takeoff_eligible"]
    assert not out["tracer_geometry_changed"]


def test_ambiguous_hash_and_unanchored_chain_abstain():
    strips = {"a": box(0, 0, 9, 200), "b": box(100, 0, 109, 200)}
    evidence = stage()
    evidence["reference_lines"][1]["bound_strip_keys"].append("a")
    assert not propose_stage_wall_positions(evidence, strips)["translations_mm"]
    evidence = stage()
    evidence["reference_lines"][0]["outer_bound"] = False
    assert not propose_stage_wall_positions(evidence, strips)["translations_mm"]
