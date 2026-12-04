from shapely.geometry import box

from pb_new_exterior_wall_preflight import _unique_enclosing_closed_component


def ring(x0, y0, x1, y1):
    return box(x0, y0, x1, y1).difference(box(x0 + 1, y0 + 1, x1 - 1, y1 - 1))


def test_detached_internal_ring_does_not_hide_exterior():
    outer = ring(0, 0, 100, 80)
    inner = ring(10, 10, 25, 30)
    assert _unique_enclosing_closed_component([inner, outer]) is outer
    assert _unique_enclosing_closed_component([outer, inner]) is outer


def test_separate_wings_remain_unresolved():
    assert _unique_enclosing_closed_component([ring(0, 0, 100, 80), ring(110, 0, 150, 30)]) is None


def test_partial_overlap_remains_unresolved():
    assert _unique_enclosing_closed_component([ring(0, 0, 100, 80), ring(90, 20, 120, 50)]) is None


def test_duplicate_envelope_remains_unresolved():
    outer = ring(0, 0, 100, 80)
    assert _unique_enclosing_closed_component([outer, outer]) is None


def test_single_and_empty_inputs():
    outer = ring(0, 0, 100, 80)
    assert _unique_enclosing_closed_component([outer]) is outer
    assert _unique_enclosing_closed_component([]) is None
