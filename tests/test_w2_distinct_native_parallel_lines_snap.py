"""W2 endpoint snap: two distinct visible parallel native lines never share a node.

Source-neutral. The default 2.5 pt snap used to fuse, for example, a 0.48 pt head line and a 0.24 pt setout line
stepped 0.72 pt sideways across an opening, or a face and its rebate line 0.7 pt away, into one node and one
chain. The tolerance itself is unchanged; only endpoints whose native lines are provably distinct are kept apart.
"""
import math
import random

import pytest

import pb_wall_room_topology_stage_a as stage_a
from pb_wall_room_topology_stage_a import (
    DEFAULT_GAP_SNAP_TOLERANCE_PT,
    _snap_geometry_indexed,
    build_wall_graph_for_viewport,
)


def line(ident, a, b, width=0.48, *, records=None):
    """A split fragment with native lineage, as W2 sees it after intersection splitting."""
    if records is None:
        records = [{"id": ident, "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1], "width": width,
                    "stroke": (0.0, 0.0, 0.0)}]
    return {
        "id": ident, "x1": float(a[0]), "y1": float(a[1]), "x2": float(b[0]), "y2": float(b[1]),
        "primitive_lineage": {"source_primitive_ids": [r["id"] for r in records], "source_records": records},
    }


def raw(ident, a, b, width=0.48):
    """A raw native segment for the full W2 pipeline."""
    return {"id": ident, "x1": float(a[0]), "y1": float(a[1]), "x2": float(b[0]), "y2": float(b[1]),
            "kind": "line", "width": width, "stroke": (0.0, 0.0, 0.0), "layer": "", "dashes": ""}


def partition(segments):
    graph = _snap_geometry_indexed(segments, include_endpoint_assignments=True)
    groups = {}
    for ident, (a, b) in graph["endpoint_snap_assignments"].items():
        groups.setdefault(a, set()).add((ident, 0))
        groups.setdefault(b, set()).add((ident, 1))
    return {frozenset(group) for group in groups.values()}


def together(segments, *ends):
    return any(set(ends) <= group for group in partition(segments))


# --- the regression ---------------------------------------------------------------------------------------------

def stepped_head_and_setout():
    # A 0.48 head line ends; 2.16 pt on, a 0.24 setout line starts 0.72 pt to the side and runs on.
    return [line("head", (174.24, 1781.36), (204.24, 1781.36), 0.48),
            line("setout", (206.40, 1780.64), (258.72, 1780.64), 0.24)]


def test_stepped_distinct_lines_across_an_opening_are_not_one_node():
    assert not together(stepped_head_and_setout(), ("head", 1), ("setout", 0))


def test_face_and_rebate_side_by_side_are_not_one_node():
    segments = [line("face", (0, 0), (100, 0)), line("rebate", (0.4, 0.7), (99.6, 0.7))]
    assert not together(segments, ("face", 0), ("rebate", 0))
    assert not together(segments, ("face", 1), ("rebate", 1))


def test_coincident_fill_boundary_does_not_hide_the_stroke_width():
    head = line("head", (0, 0), (40, 0), records=[
        {"id": "stroke", "x1": 0, "y1": 0, "x2": 40, "y2": 0, "width": 0.48, "stroke": (0, 0, 0)},
        {"id": "fill-edge", "x1": 0, "y1": 0, "x2": 40, "y2": 0, "width": 0.0, "stroke": None},
    ])
    assert not together([head, line("setout", (42.1, -0.72), (90, -0.72), 0.24)], ("head", 1), ("setout", 0))


def test_full_w2_pipeline_keeps_the_head_and_setout_chains_apart():
    graph = build_wall_graph_for_viewport([
        raw("head", (174.24, 1781.36), (204.24, 1781.36), 0.48),
        raw("setout", (206.40, 1780.64), (258.72, 1780.64), 0.24),
    ])
    for edge in graph["edges"]:
        ids = set(edge["primitive_lineage"]["source_primitive_ids"])
        assert not ({"head", "setout"} <= ids)
    by_node = {}
    for edge in graph["edges"]:
        for node in (edge["a"], edge["b"]):
            by_node.setdefault(node, set()).update(edge["primitive_lineage"]["source_primitive_ids"])
    assert all(not ({"head", "setout"} <= ids) for ids in by_node.values())


# --- what must still join ---------------------------------------------------------------------------------------

def test_exact_duplicate_and_reversed_ink_still_join():
    segments = [line("a", (0, 0), (100, 0)), line("b", (100, 0), (0, 0))]
    assert together(segments, ("a", 0), ("b", 1)) and together(segments, ("a", 1), ("b", 0))


def test_jittered_duplicate_inside_the_painted_band_still_joins():
    segments = [line("a", (0, 0), (100, 0)), line("b", (0.1, 0.2), (100, 0.2))]
    assert together(segments, ("a", 0), ("b", 0)) and together(segments, ("a", 1), ("b", 1))


def test_genuine_continuous_wall_gap_still_closes():
    segments = [line("a", (0, 0), (50, 0)), line("b", (51.5, 0.1), (100, 0.1))]
    assert together(segments, ("a", 1), ("b", 0))


def test_corner_within_tolerance_still_joins():
    segments = [line("a", (0, 0), (100, 0)), line("b", (101.2, 0.8), (101.2, 80))]
    assert together(segments, ("a", 1), ("b", 0))


def test_t_junction_still_joins():
    segments = [line("a1", (0, 0), (50, 0)), line("a2", (50, 0), (100, 0)), line("stem", (50, 1.2), (50, 60))]
    assert together(segments, ("a1", 1), ("a2", 0), ("stem", 0))


def test_short_cap_between_close_faces_still_joins_both_faces():
    # Faces 2.2 pt apart (inside the tolerance) stay two faces; the short caps still close them.
    segments = [line("f1", (0, 0), (100, 0)), line("f2", (0, 2.2), (100, 2.2)),
                line("c1", (0, 0), (0, 2.2)), line("c2", (100, 0), (100, 2.2))]
    groups = partition(segments)
    assert not together(segments, ("f1", 0), ("f2", 0)) and not together(segments, ("f1", 1), ("f2", 1))
    assert {("f1", 0), ("c1", 0)} <= next(g for g in groups if ("f1", 0) in g)
    assert {("f2", 0), ("c1", 1)} <= next(g for g in groups if ("f2", 0) in g)
    assert len(groups) == 4


def test_glazing_lines_stay_distinct_from_the_frame_faces():
    segments = [line("frame-out", (0, 0), (60, 0), 0.35), line("glass-1", (0, 0.9), (60, 0.9), 0.18),
                line("glass-2", (0, 1.5), (60, 1.5), 0.18), line("frame-in", (0, 2.4), (60, 2.4), 0.35)]
    groups = partition(segments)
    assert len(groups) == 8
    assert all(len(group) == 1 for group in groups)


def test_unknown_native_width_keeps_the_legacy_join():
    hairline = line("a", (0, 0), (100, 0), 0.0)
    assert together([hairline, line("b", (0, 0.7), (100, 0.7))], ("a", 0), ("b", 0))
    no_lineage = {"id": "c", "x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0}
    assert together([no_lineage, line("d", (0, 0.7), (100, 0.7))], ("c", 0), ("d", 0))


def test_shared_source_primitive_is_never_vetoed():
    rec = {"id": "same", "x1": 0, "y1": 0, "x2": 100, "y2": 0, "width": 0.48, "stroke": (0, 0, 0)}
    segments = [line("a", (0, 0), (100, 0), records=[rec]), line("b", (0, 0.7), (100, 0.7), records=[rec])]
    assert together(segments, ("a", 0), ("b", 0))


def test_tolerance_and_its_cap_are_unchanged():
    assert DEFAULT_GAP_SNAP_TOLERANCE_PT == 2.5
    assert not together([line("a", (0, 0), (50, 0)), line("b", (52.6, 0), (100, 0))], ("a", 1), ("b", 0))


def test_exact_and_shadow_modes_keep_historical_membership():
    segments = [line("face", (0, 0), (100, 0)), line("rebate", (0.4, 0.7), (99.6, 0.7))]
    shadow = _snap_geometry_indexed(segments, complete_link_snap_shadow=True, include_endpoint_assignments=True)
    assignments = shadow["endpoint_snap_assignments"]
    assert assignments["face"][0] == assignments["rebate"][0]


# --- invariance -------------------------------------------------------------------------------------------------

SCENARIOS = {
    "stepped": stepped_head_and_setout,
    "face-rebate": lambda: [line("face", (0, 0), (100, 0)), line("rebate", (0.4, 0.7), (99.6, 0.7))],
    "thin-wall": lambda: [line("f1", (0, 0), (100, 0)), line("f2", (0, 2.2), (100, 2.2)),
                          line("c1", (0, 0), (0, 2.2)), line("c2", (100, 0), (100, 2.2))],
    "duplicate": lambda: [line("a", (0, 0), (100, 0)), line("b", (100, 0), (0, 0))],
    "tee": lambda: [line("a1", (0, 0), (50, 0)), line("a2", (50, 0), (100, 0)), line("stem", (50, 1.2), (50, 60))],
}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_permutation_invariance(name):
    expected = partition(SCENARIOS[name]())
    rng = random.Random(7)
    for _ in range(12):
        segments = SCENARIOS[name]()
        rng.shuffle(segments)
        assert partition(segments) == expected


def transform(segments, angle_deg, scale, shift):
    c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))

    def move(x, y):
        return (scale * (c * x - s * y) + shift[0], scale * (s * x + c * y) + shift[1])
    out = []
    for seg in segments:
        a, b = move(seg["x1"], seg["y1"]), move(seg["x2"], seg["y2"])
        records = [{**r, "width": r["width"] * scale} for r in seg["primitive_lineage"]["source_records"]]
        out.append(line(seg["id"], a, b, records=records))
    return out


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_rotation_and_translation_invariance(name):
    assert partition(transform(SCENARIOS[name](), 37.0, 1.0, (311.7, -42.3))) == partition(SCENARIOS[name]())


def test_scale_invariance_where_the_drawing_stays_inside_the_tolerance():
    # Scaling a drawing scales its stroke widths with it: the side-by-side decision is unchanged.
    for name in ("stepped", "face-rebate", "duplicate"):
        assert partition(transform(SCENARIOS[name](), 0.0, 0.5, (0, 0))) == partition(SCENARIOS[name]())


def test_the_veto_reads_only_native_evidence(monkeypatch):
    calls = []
    original = stage_a._native_face_evidence
    monkeypatch.setattr(stage_a, "_native_face_evidence", lambda seg: calls.append(seg["id"]) or original(seg))
    partition(stepped_head_and_setout())
    assert sorted(calls) == ["head", "setout"]


@pytest.mark.parametrize("mode", [
    {"tolerance_pt": 0.0, "exact_endpoint_index_shadow": True},
    {"complete_link_snap_shadow": True},
])
def test_exact_and_shadow_modes_keep_the_historical_single_pass_node_order(mode):
    unknown = {"id": "unknown", "x1": 0.0, "y1": 50.0, "x2": 100.0, "y2": 50.0}
    native = line("native", (0, 0), (100, 0))
    graph = _snap_geometry_indexed([unknown, native], **mode)
    assert [(edge["id"], edge["a"], edge["b"]) for edge in graph["edges"]] == [("unknown", 0, 1), ("native", 2, 3)]


# --- MAX 00:15 AEST: reversal, long-first placement and unknown-width bridges -----------------------------------

def coordinate_partition(segments):
    """Endpoint groups keyed by (segment id, source coordinate): independent of segment direction."""
    graph = _snap_geometry_indexed(segments, include_endpoint_assignments=True)
    by_id = {seg["id"]: seg for seg in segments}
    groups = {}
    for ident, (a, b) in graph["endpoint_snap_assignments"].items():
        seg = by_id[ident]
        groups.setdefault(a, set()).add((ident, round(seg["x1"], 9), round(seg["y1"], 9)))
        groups.setdefault(b, set()).add((ident, round(seg["x2"], 9), round(seg["y2"], 9)))
    return {frozenset(group) for group in groups.values()}


def reversed_segment(seg):
    out = line(seg["id"], (seg["x2"], seg["y2"]), (seg["x1"], seg["y1"]),
               records=seg["primitive_lineage"]["source_records"]) if seg.get("primitive_lineage") else \
        {**seg, "x1": seg["x2"], "y1": seg["y2"], "x2": seg["x1"], "y2": seg["y1"]}
    return out


def fill_only(ident, a, b):
    return line(ident, a, b, records=[{"id": ident, "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                                       "width": 0.0, "stroke": None}])


SCENARIOS["fill-bridge"] = lambda: [line("head", (0, 0), (40, 0), 0.48),
                                    line("setout", (42.1, -0.72), (90, -0.72), 0.24),
                                    fill_only("bridge", (40, 0), (42.1, -0.72)),
                                    fill_only("between", (41.0, -0.36), (41.0, -40.0))]
SCENARIOS["fill-tee"] = lambda: [line("a1", (0, 0), (50, 0)), line("a2", (50, 0), (100, 0)),
                                 fill_only("stem", (50, 1.2), (50, 60))]


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_reversed_segment_and_permutation_invariance_of_long_first_placement(name):
    expected = coordinate_partition(SCENARIOS[name]())
    rng = random.Random(11)
    for _ in range(16):
        segments = [reversed_segment(seg) if rng.random() < 0.5 else seg for seg in SCENARIOS[name]()]
        rng.shuffle(segments)
        assert coordinate_partition(segments) == expected


def test_unknown_width_fill_ends_cannot_transitively_fuse_separated_painted_bands():
    rng = random.Random(3)
    for _ in range(24):
        segments = SCENARIOS["fill-bridge"]()
        rng.shuffle(segments)
        graph = _snap_geometry_indexed(segments, include_endpoint_assignments=True)
        ends = graph["endpoint_snap_assignments"]
        assert ends["head"][1] != ends["setout"][0]
        # The fill bridge is an edge between the two nodes, never a node holding both bands.
        assert {ends["bridge"][0], ends["bridge"][1]} == {ends["head"][1], ends["setout"][0]}
        assert ends["between"][0] in (ends["head"][1], ends["setout"][0])


def test_unknown_width_fill_stem_still_connects_at_a_t_junction():
    for segments in (SCENARIOS["fill-tee"](), list(reversed(SCENARIOS["fill-tee"]()))):
        assert together(segments, ("a1", 1), ("a2", 0), ("stem", 0))


def test_full_pipeline_keeps_bands_apart_with_a_fill_bridge_and_stays_one_connected_component():
    graph = build_wall_graph_for_viewport([
        raw("head", (0, 0), (40, 0), 0.48), raw("setout", (42.1, -0.72), (90, -0.72), 0.24),
        {**raw("bridge", (40, 0), (42.1, -0.72), 0.0), "stroke": None},
    ])
    by_node = {}
    for edge in graph["edges"]:
        for node in (edge["a"], edge["b"]):
            by_node.setdefault(node, set()).update(
                i for i in edge["primitive_lineage"]["source_primitive_ids"] if i != "bridge")
    assert all(not ({"head", "setout"} <= ids) for ids in by_node.values())
    parent = {}

    def root(n):
        while parent.setdefault(n, n) != n:
            n = parent[n]
        return n
    for edge in graph["edges"]:
        parent[root(edge["a"])] = root(edge["b"])
    assert len({root(n) for n in by_node}) == 1
