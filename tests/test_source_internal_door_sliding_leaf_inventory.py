"""Robe/linen sliding-leaf openings are a third internal door family (3Laurel task 7).

Before this change the internal door inventory listed only swing symbols and "CS" cavity-slider callouts, so a
sliding robe or linen front (frame box at each end, two overlapping leaves) was invisible to the census. The ring
builder already closes those openings topologically; the inventory now classifies each such closure against the
other two families without double counting and without letting a sliding leaf impersonate an access door.
"""
from __future__ import annotations

import copy

import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    KIND_SLIDING_LEAF,
    KIND_SWING,
    LayeredDoorwayClosure,
)
from pb_source_internal_door_completeness_shadow import (
    SLIDING_LEAF_CLOSURE_KIND,
    SLIDING_LEAF_STATUS_AMBIGUOUS_CAVITY,
    SLIDING_LEAF_STATUS_CAVITY_SLIDER,
    SLIDING_LEAF_STATUS_MALFORMED,
    SLIDING_LEAF_STATUS_SWING_CONFLICT,
    SLIDING_LEAF_STATUS_TOPOLOGY_ONLY,
    SourceInternalDoorMark,
    classify_sliding_leaf_closures,
    inspect_source_internal_door_completeness,
)
from pb_source_native_cavity_slider_jamb_shadow import NativeCavitySliderThreshold
from test_layered_wall_doorway_room_ring_shadow_v1 import robe_room, sliding


def _closure(cid="c1", *, kind=KIND_SLIDING_LEAF, horizontal=True, band=(28.0, 30.0), gap=(44.4, 94.0), native=(7, 8)):
    return LayeredDoorwayClosure(cid, kind, horizontal, band, gap, native, ())


def _cavity(word=3, *, horizontal=True, band=(28.0, 30.0), clear=(46.0, 92.0)):
    return NativeCavitySliderThreshold(word, word + 1, 820, horizontal, band, clear, (1, 2), (4,), 5, 0)


def _swing(arc_id=11, bounds=(60.0, 20.0, 75.0, 35.0)):
    return SourceInternalDoorMark("native_swing_arc_leaf", "NEEDS_HOST", bounds, native_path_ids=(arc_id, arc_id + 1))


def test_kind_constant_matches_the_ring_builder():
    assert SLIDING_LEAF_CLOSURE_KIND == KIND_SLIDING_LEAF


def test_plain_sliding_leaf_is_a_robe_linen_opening():
    (mark,) = classify_sliding_leaf_closures([_closure()])
    assert mark.status == SLIDING_LEAF_STATUS_TOPOLOGY_ONLY
    assert mark.native_path_ids == (7, 8)
    d = mark.to_dict()
    assert d["kind"] == "native_sliding_leaf_frame"
    assert d["physical_opening_authenticated"] is False and d["measurement_authorized"] is False


def test_swing_and_stroke_closures_are_not_sliding_leaves():
    assert classify_sliding_leaf_closures([_closure(kind=KIND_SWING), _closure(kind="stroke_closure")]) == ()


def test_same_opening_as_a_cavity_slider_is_not_a_second_door():
    (mark,) = classify_sliding_leaf_closures([_closure()], [_cavity(word=3)])
    assert mark.status == SLIDING_LEAF_STATUS_CAVITY_SLIDER
    assert mark.cavity_slider_word_indices == (3,)


@pytest.mark.parametrize("cavity", [
    _cavity(horizontal=False, band=(44.0, 46.0), clear=(28.0, 30.0)),   # other orientation
    _cavity(band=(60.0, 62.0)),                                         # another wall band
    _cavity(clear=(100.0, 140.0)),                                      # same band, another opening
    _cavity(clear=(80.0, 120.0)),                                       # overlaps less than half
])
def test_cavity_slider_elsewhere_does_not_absorb_the_sliding_leaf(cavity):
    (mark,) = classify_sliding_leaf_closures([_closure()], [cavity])
    assert mark.status == SLIDING_LEAF_STATUS_TOPOLOGY_ONLY
    assert mark.cavity_slider_word_indices == ()


def test_two_cavity_matches_are_ambiguous():
    (mark,) = classify_sliding_leaf_closures([_closure()], [_cavity(word=3), _cavity(word=9)])
    assert mark.status == SLIDING_LEAF_STATUS_AMBIGUOUS_CAVITY
    assert mark.cavity_slider_word_indices == (3, 9)


def test_swing_symbol_in_the_opening_is_a_conflict_not_an_access_door():
    (mark,) = classify_sliding_leaf_closures([_closure()], [], [_swing(11)])
    assert mark.status == SLIDING_LEAF_STATUS_SWING_CONFLICT
    assert mark.swing_arc_path_ids == (11,)


def test_swing_symbol_elsewhere_is_ignored():
    (mark,) = classify_sliding_leaf_closures([_closure()], [], [_swing(11, (200.0, 200.0, 215.0, 215.0))])
    assert mark.status == SLIDING_LEAF_STATUS_TOPOLOGY_ONLY


@pytest.mark.parametrize("bad", [
    _closure(horizontal=None),
    _closure(band=(30.0, 28.0)),
    _closure(gap=(94.0, 44.4)),
    _closure(gap=(50.0, 50.0)),
    _closure(gap=(float("nan"), 94.0)),
    _closure(band=None),
])
def test_malformed_closure_is_reported_not_counted(bad):
    (mark,) = classify_sliding_leaf_closures([bad])
    assert mark.status == SLIDING_LEAF_STATUS_MALFORMED


def test_vertical_closures_and_order_independence():
    closures = [_closure("a"), _closure("b", horizontal=False, band=(10.0, 12.0), gap=(40.0, 80.0))]
    cavity = [_cavity(word=4, horizontal=False, band=(10.0, 12.0), clear=(42.0, 78.0))]
    forward = classify_sliding_leaf_closures(closures, cavity)
    backward = classify_sliding_leaf_closures(list(reversed(closures)), cavity)
    assert forward == backward
    assert {m.closure_id: m.status for m in forward} == {
        "a": SLIDING_LEAF_STATUS_TOPOLOGY_ONLY, "b": SLIDING_LEAF_STATUS_CAVITY_SLIDER,
    }


# --- through the inventory -------------------------------------------------------------------------------------


def test_inventory_without_closures_reports_unknown_not_zero():
    report = inspect_source_internal_door_completeness([], [])
    assert report.sliding_leaf_marks == ()
    assert report.to_dict()["sliding_leaf_opening_count"] is None


def test_inventory_with_empty_closures_reports_zero():
    report = inspect_source_internal_door_completeness([], [], sliding_leaf_closures=())
    assert report.to_dict()["sliding_leaf_opening_count"] == 0


def test_sliding_leaf_marks_stay_out_of_swing_and_cavity_marks():
    rows = robe_room()
    result = sliding(rows)
    report = inspect_source_internal_door_completeness(rows, [], page_index=0, sliding_leaf_closures=result.closures)
    assert report.sliding_leaf_opening_count == 1
    assert all(m.kind in {"native_swing_arc_leaf", "native_cavity_slider_callout"} for m in report.marks)
    without = inspect_source_internal_door_completeness(rows, [], page_index=0)
    assert report.marks == without.marks
    assert report.swing_symbol_count == without.swing_symbol_count
    assert report.cavity_slider_callout_count == without.cavity_slider_callout_count


def test_real_ring_builder_robe_front_end_to_end_and_no_mutation():
    rows = robe_room()
    before = copy.deepcopy(rows)
    result = sliding(rows)
    closures = [c for c in result.closures if c.kind == KIND_SLIDING_LEAF]
    assert len(closures) == 1
    report = inspect_source_internal_door_completeness(rows, [], page_index=0, sliding_leaf_closures=result.closures)
    (mark,) = report.sliding_leaf_marks
    assert mark.status == SLIDING_LEAF_STATUS_TOPOLOGY_ONLY
    assert mark.closure_id == closures[0].closure_id
    assert mark.interval_pdf_pts == pytest.approx(closures[0].gap_interval)
    assert report.to_dict()["sliding_leaf_opening_count"] == 1
    assert report.to_dict()["physical_door_count_is_not_established"] is True
    assert [r["items"] for r in rows] == [r["items"] for r in before]


def test_defective_robe_front_yields_no_sliding_leaf_opening():
    rows = robe_room(leaves=1)   # one leaf: the ring builder refuses the closure
    report = inspect_source_internal_door_completeness(
        rows, [], page_index=0, sliding_leaf_closures=sliding(rows).closures,
    )
    assert report.sliding_leaf_opening_count == 0
