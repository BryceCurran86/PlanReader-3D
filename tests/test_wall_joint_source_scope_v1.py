"""Native wall-joint provenance must not be inferred from conflicting scope aliases."""
from types import SimpleNamespace

import pytest
from shapely.geometry import Polygon, box

from pb_source_wall_joint_paint_continuity import (
    _bar_scope, _scope, detect_source_wall_joint_paint,
)


@pytest.mark.parametrize("row", [
    {"viewport_id": "a", "source_viewport_id": "b"},
    {"viewport_id": True}, {"source_viewport_id": 3},
    {"viewport_id": " a"}, {"viewport_id": " "},
    None,
])
def test_invalid_viewport_ownership_is_not_unscoped(row):
    assert _scope(row) is None
    bar = SimpleNamespace(native_path_indices=lambda: (0,))
    assert _bar_scope(bar, [row]) is None


@pytest.mark.parametrize("row, expected", [
    ({}, ""), ({"viewport_id": None}, ""),
    ({"viewport_id": "a"}, "a"),
    ({"source_viewport_id": "a"}, "a"),
    ({"viewport_id": "a", "source_viewport_id": "a"}, "a"),
])
def test_consistent_scope_is_preserved(row, expected):
    assert _scope(row) == expected


def _fixture():
    rows = [
        {"viewport_id": "plan"},
        {"viewport_id": "plan"},
        {"viewport_id": "plan", "layer": "wall-external",
         "fill": (0., 0., 0.), "fill_opacity": 1.},
    ]
    bars = [
        SimpleNamespace(polygon=box(-10, 0, 0, 4), native_path_indices=lambda: (0,)),
        SimpleNamespace(polygon=box(0, 4, 4, 14), native_path_indices=lambda: (1,)),
    ]
    joint = box(0, 0, 4, 4)
    return rows, bars, joint


def test_conflicting_joint_alias_does_not_borrow_other_viewport(monkeypatch):
    import pb_source_wall_joint_paint_continuity as m
    monkeypatch.setattr(m, "is_explicit_wall_layer_name", lambda _: True)
    rows, bars, joint = _fixture()
    def detect():
        return detect_source_wall_joint_paint([(2, joint)], source_drawings=rows, wall_bars=bars)
    assert len(detect()) == 1
    rows[2]["source_viewport_id"] = "other-plan"
    assert detect() == ()


def test_hole_cannot_be_erased_by_exterior_only_receipt(monkeypatch):
    import pb_source_wall_joint_paint_continuity as m
    monkeypatch.setattr(m, "is_explicit_wall_layer_name", lambda _: True)
    rows, bars, joint = _fixture()
    hole = Polygon(joint.exterior.coords, [box(1, 1, 2, 2).exterior.coords])
    assert detect_source_wall_joint_paint([(2, joint)], source_drawings=rows, wall_bars=bars)
    assert not detect_source_wall_joint_paint([(2, hole)], source_drawings=rows, wall_bars=bars)


def test_conflicting_host_alias_cannot_supply_second_flush_side(monkeypatch):
    import pb_source_wall_joint_paint_continuity as m
    monkeypatch.setattr(m, "is_explicit_wall_layer_name", lambda _: True)
    rows, bars, joint = _fixture()
    rows[1]["source_viewport_id"] = "foreign"
    assert not detect_source_wall_joint_paint([(2, joint)], source_drawings=rows, wall_bars=bars)
