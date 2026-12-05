"""A cavity-slider callout types only a wall gap of its printed leaf width.

Synthetic gaps and marks only: no job names, pages or coordinates.
"""
from __future__ import annotations

from types import SimpleNamespace

from pb_vr_source_plan_scene_builder import (
    UNCONFIRMED_DOORWAY_GAP_KIND,
    _cavity_callout_width_matches_gap,
    _corroborate_unresolved_gaps_with_door_marks,
)

M_PER_PT = (25.4 / 72.0) * 100.0 / 1000.0  # 1:100 -> ~0.03528 m/pt


def _callout(x0, y0, x1, y1, width_mm=None):
    mark = {"kind": "native_cavity_slider_callout", "bounds_pdf_pts": [x0, y0, x1, y1]}
    if width_mm is not None:
        mark["label_width_mm"] = width_mm
    return mark


def _gap(horizontal, band, lo, span_m):
    return SimpleNamespace(horizontal=horizontal, band=band, lo=lo, hi=lo + span_m / M_PER_PT)


def test_gap_matching_printed_leaf_width_is_typed_cavity():
    g = _gap(True, (100.0, 102.0), 200.0, 0.90)
    _, ops = _corroborate_unresolved_gaps_with_door_marks(
        [g], [_callout(205.0, 103.0, 212.0, 110.0, 870)], m_per_pt=M_PER_PT
    )
    assert [k for _, k in ops] == ["native_cavity_slider_callout"]


def test_wider_doorless_gap_beside_the_callout_stays_closed_as_passage():
    # Vertical passage gap whose end sits next to the callout of another door:
    # room topology keeps the closure, the type becomes an open passage.
    g = _gap(False, (139.0, 141.0), 60.0, 1.42)
    mark = _callout(128.0, 101.0, 135.0, 109.0, 870)
    rects, ops = _corroborate_unresolved_gaps_with_door_marks([g], [mark], m_per_pt=M_PER_PT)
    assert len(rects) == 1
    assert [k for _, k in ops] == [UNCONFIRMED_DOORWAY_GAP_KIND]


def test_narrower_gap_than_printed_width_is_not_typed_cavity():
    g = _gap(True, (100.0, 102.0), 200.0, 0.55)
    mark = _callout(203.0, 103.0, 210.0, 110.0, 1200)
    _, ops = _corroborate_unresolved_gaps_with_door_marks([g], [mark], m_per_pt=M_PER_PT)
    assert [k for _, k in ops] == [UNCONFIRMED_DOORWAY_GAP_KIND]


def test_unaligned_callout_still_matches_nothing():
    g = _gap(True, (100.0, 102.0), 200.0, 1.42)
    mark = _callout(400.0, 103.0, 407.0, 110.0, 870)
    assert _corroborate_unresolved_gaps_with_door_marks([g], [mark], m_per_pt=M_PER_PT) == ([], [])


def test_callout_without_printed_width_keeps_geometry_only_gate():
    g = _gap(True, (100.0, 102.0), 200.0, 1.40)
    _, ops = _corroborate_unresolved_gaps_with_door_marks(
        [g], [_callout(205.0, 103.0, 212.0, 110.0)], m_per_pt=M_PER_PT
    )
    assert len(ops) == 1


def test_width_tolerance_allows_frame_allowance_both_ways():
    mark = {"label_width_mm": 820}
    assert _cavity_callout_width_matches_gap(mark, 0.82)
    assert _cavity_callout_width_matches_gap(mark, 1.02)
    assert _cavity_callout_width_matches_gap(mark, 0.62)
    assert not _cavity_callout_width_matches_gap(mark, 1.10)
    assert _cavity_callout_width_matches_gap({"label_width_mm": "bad"}, 3.0)
