import pytest

from pb_source_cross_view_floor_correspondence_shadow import LineIndex, axis_support


@pytest.mark.parametrize("orient", ["H", "V"])
@pytest.mark.parametrize("dx,dy", [(0.0, 0.0), (30.0, -15.0), (-30.0, 15.0)])
def test_nearby_duplicate_target_strokes_do_not_multiply_support(orient, dx, dy):
    source = {"H": {}, "V": {}}
    target = {"H": {}, "V": {}}
    dc, da = (dy, dx) if orient == "H" else (dx, dy)
    source[orient][100.0] = [(0.0, 100.0)]
    target[orient][100.0 + dc] = [(da, da + 100.0)]
    target[orient][100.0 + dc + 0.02] = [(da, da + 100.0)]
    assert axis_support(source, LineIndex(target), orient, dx, dy) == pytest.approx(100.0)


def test_partially_overlapping_target_strokes_count_union_only():
    source = {"H": {10.0: [(0.0, 100.0)]}, "V": {}}
    target = {"H": {10.0: [(0.0, 40.0)], 10.02: [(20.0, 60.0), (80.0, 90.0)]}, "V": {}}
    assert axis_support(source, LineIndex(target), "H", 0.0, 0.0) == pytest.approx(70.0)


def test_distinct_target_outside_tolerance_does_not_add_support():
    source = {"H": {10.0: [(0.0, 100.0)]}, "V": {}}
    target = {"H": {10.0: [(0.0, 40.0)], 10.2: [(40.0, 100.0)]}, "V": {}}
    assert axis_support(source, LineIndex(target), "H", 0.0, 0.0) == pytest.approx(40.0)
