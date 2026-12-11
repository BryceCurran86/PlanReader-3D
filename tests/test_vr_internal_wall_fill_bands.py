"""VR internal walls from solid wall-layer fills the room tracer kept as barrier fills.

Synthetic geometry only; no job coordinates, names or expected values.
"""
from __future__ import annotations

import pytest
from shapely.geometry import box

from pb_vr_source_plan_scene_builder import SourceWallSegment, _internal_walls_from_recorded_wall_fills

M_PER_PT = 0.035
BBOX = (0.0, 0.0, 1000.0, 1000.0)


def _to_m(x, y):
    return (round(x * M_PER_PT, 4), round(y * M_PER_PT, 4))


def _run(fills, layers, existing=(), excluded=frozenset()):
    drawings = [{"layer": layer} for layer in layers]
    return _internal_walls_from_recorded_wall_fills(
        fills, drawings, list(existing), _to_m, M_PER_PT,
        footprint_bbox_pt=BBOX, excluded_path_ids=set(excluded),
    )


def test_vertical_pocket_wall_fill_becomes_an_internal_wall():
    out = _run({(0, "k"): box(100.0, 100.0, 102.5, 160.0)}, ["Enclosure_WallInternal"])
    assert len(out) == 1
    w = out[0]
    assert w.role == "internal" and w.native_path_ids == (0,) and w.thickness_authority == ""
    assert w.thickness_m == pytest.approx(2.5 * M_PER_PT)
    assert w.start_m == _to_m(101.25, 100.0) and w.end_m == _to_m(101.25, 160.0)


def test_horizontal_band_in_a_differently_named_wall_layer():
    out = _run({(0, "k"): box(200.0, 300.0, 260.0, 302.0)}, ["A-WALL-PART"])
    assert len(out) == 1 and out[0].start_m[1] == out[0].end_m[1]


@pytest.mark.parametrize(
    "poly,layer",
    [
        (box(100.0, 100.0, 102.5, 160.0), "Finish_Floor"),        # not a wall layer
        (box(100.0, 100.0, 102.5, 160.0), ""),                    # anonymous
        (box(100.0, 100.0, 110.0, 120.0), "Enclosure_WallInternal"),  # not elongated
        (box(100.0, 100.0, 102.5, 104.0), "Enclosure_WallInternal"),  # too short
        (box(100.0, 100.0, 120.0, 300.0), "Enclosure_WallInternal"),  # thicker than any wall
        (box(1500.0, 100.0, 1502.5, 160.0), "Enclosure_WallInternal"),  # outside the footprint
    ],
)
def test_non_wall_or_implausible_fills_are_ignored(poly, layer):
    assert _run({(0, "k"): poly}, [layer]) == []


def test_fill_already_covered_by_a_strip_wall_is_not_duplicated():
    existing = [SourceWallSegment("w", "internal", _to_m(101.25, 90.0), _to_m(101.25, 170.0), 0.09)]
    assert _run({(0, "k"): box(100.0, 100.0, 102.5, 160.0)}, ["Enclosure_WallInternal"], existing) == []


def test_party_wall_paths_are_excluded():
    fills = {(0, "k"): box(100.0, 100.0, 102.5, 160.0)}
    assert _run(fills, ["Enclosure_WallInternal"], excluded={0}) == []


def test_notched_native_fill_never_invents_wall_across_missing_source_ink():
    from shapely.geometry import Polygon,LineString
    # Two long parallel wall-width bands separated by a recessed middle.
    poly=Polygon([(100,100),(160,100),(160,106),(140,106),(140,102),(100,102)])
    out=_run({(0,"notch"):poly},["Enclosure_WallInternal"])
    assert out
    original=Polygon([_to_m(*p) for p in poly.exterior.coords])
    for w in out:
        body=LineString([w.start_m,w.end_m]).buffer(w.thickness_m/2,cap_style=2)
        assert body.difference(original).area<1e-6
        assert w.native_path_ids==(0,)
