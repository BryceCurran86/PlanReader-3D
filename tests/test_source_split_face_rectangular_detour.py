"""Fabricated wall boxes whose faces are split by collinear vertices (3Laurel task 4).

A contour chained from wall pieces keeps a vertex at every piece joint, so an unsupported box can arrive with its
returns or far face split into several collinear edges. Pass 2 only inspected four consecutive vertices and left
those boxes in the footprint. Pass 2b audits the collinear-reduced corners with the same gates.

Second defect: ``_orthogonal_corner`` read a piece shorter than the snap in BOTH axes as both a horizontal and a
vertical face, so pass 1b fabricated a corner and destroyed (or bevelled) a PAINTED recess. Painted recesses must keep
their exact area.
"""
from __future__ import annotations

import copy

import pytest

from pb_source_unsupported_rectangular_detour_shadow import (
    _collinear_through,
    _corner_vertex_indices,
    _orthogonal_corner,
    collapse_unsupported_rectangular_detours,
)

H, W = 300.0, 400.0
_FRAME_INK = ((0.0, 0.0, 0.0, H), (0.0, H, W, H), (W, H, W, 0.0), (W, 0.0, 0.0, 0.0))
SPLIT_REASON = "collapsed_unsupported_rectangular_detour_with_split_faces"


def _area(pts):
    n = len(pts)
    return abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) / 2.0


def _scene(*recesses, painted=False, base_ink=_FRAME_INK):
    pts = [(0.0, 0.0)]
    ink = list(base_ink)
    for recess in recesses:
        recess = [(float(x), float(y)) for x, y in recess]
        pts.extend(recess)
        if painted:
            ink.extend((*p, *q) for p, q in zip(recess, recess[1:]))
    pts += [(0.0, H), (W, H), (W, 0.0)]
    return pts, tuple(ink)


def _rect():
    return [(0.0, 0.0), (0.0, H), (W, H), (W, 0.0)]


def _reduced(pts):
    """Drop vertices that only split a straight run (a collapse keeps base corners A and D as collinear points)."""
    ring = [(round(x, 3), round(y, 3)) for x, y in pts]
    keep = [ring[i] for i in _corner_vertex_indices(ring, tol=1e-6)]
    return keep


def _same_ring(a, b):
    """Same closed shape up to start index, direction and collinear split vertices."""
    ra = _reduced(a)
    rb = _reduced(b)
    if len(ra) != len(rb):
        return False
    return any(ra == rb[k:] + rb[:k] for k in range(len(rb))) or any(
        ra == list(reversed(rb))[k:] + list(reversed(rb))[:k] for k in range(len(rb))
    )


SPLIT_BOXES = {
    "split_far_face": [(0, 100), (20, 100), (20, 115), (20, 130), (0, 130)],
    "split_first_return": [(0, 100), (10, 100), (20, 100), (20, 130), (0, 130)],
    "split_second_return": [(0, 100), (20, 100), (20, 130), (12, 130), (0, 130)],
    "split_every_face": [(0, 100), (7, 100), (20, 100), (20, 110), (20, 121), (20, 130), (9, 130), (0, 130)],
}


@pytest.mark.parametrize("name", sorted(SPLIT_BOXES))
def test_unsupported_split_face_box_collapses_to_base(name):
    pts, ink = _scene(SPLIT_BOXES[name])
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert _same_ring(r.polygon_pdf_pts, _rect()), r.polygon_pdf_pts
    assert r.collapsed_detour_count >= 1
    assert r.measurement_authorized is False
    assert "exterior_contour_candidate_only" in r.reason_codes


def test_split_far_face_box_was_missed_by_four_vertex_pass():
    pts, ink = _scene(SPLIT_BOXES["split_far_face"])
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert SPLIT_REASON in r.reason_codes
    assert r.collapsed_detour_count == 1


def test_two_split_boxes_on_one_wall_both_collapse():
    pts, ink = _scene(
        [(0, 60), (18, 60), (18, 75), (18, 90), (0, 90)],
        [(0, 180), (12, 180), (25, 180), (25, 210), (0, 210)],
    )
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert _same_ring(r.polygon_pdf_pts, _rect())
    assert r.collapsed_detour_count == 2


def test_split_box_across_ring_start_wraps():
    pts, ink = _scene(SPLIT_BOXES["split_every_face"])
    k = pts.index((7.0, 100.0)) + 1  # start the ring inside the box
    rotated = pts[k:] + pts[:k]
    r = collapse_unsupported_rectangular_detours(rotated, ink)
    assert _same_ring(r.polygon_pdf_pts, _rect())


@pytest.mark.parametrize("name", sorted(SPLIT_BOXES))
def test_painted_split_recess_is_retained_exactly(name):
    pts, ink = _scene(SPLIT_BOXES[name], painted=True)
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert SPLIT_REASON not in r.reason_codes
    assert _area(r.polygon_pdf_pts) == pytest.approx(_area(pts), abs=1e-6)
    out = {(round(x, 3), round(y, 3)) for x, y in r.polygon_pdf_pts}
    assert {(20.0, 100.0), (20.0, 130.0)} <= out


def test_split_box_without_painted_base_is_retained():
    # The base chord A-D has no wall ink: the box may be the real wall line, never collapsed.
    base_with_hole = ((0.0, 0.0, 0.0, 90.0), (0.0, 140.0, 0.0, H), *_FRAME_INK[1:])
    pts, ink = _scene(SPLIT_BOXES["split_far_face"], base_ink=base_with_hole)
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert SPLIT_REASON not in r.reason_codes
    assert _area(r.polygon_pdf_pts) == pytest.approx(_area(pts), abs=1e-6)


@pytest.mark.parametrize(
    "recess",
    [
        # far face split 2pt from its corner: main bevelled the painted corner (+20 pt^2)
        [(0, 100), (20, 100), (20, 102), (20, 130), (0, 130)],
        # splits within 2.5pt of both far corners: main destroyed the whole painted recess
        [(0, 100), (18, 100), (20, 100), (20, 102), (20, 128), (20, 130), (18, 130), (0, 130)],
        # narrow painted recess with split returns (the reproduction on main 4e0c355)
        [(0, 221.94), (7.5, 221.94), (9.36, 221.94), (9.36, 234.85), (7.5, 234.85), (0, 234.85)],
    ],
)
def test_painted_recess_with_sub_snap_pieces_keeps_exact_area(recess):
    pts, ink = _scene(recess, painted=True)
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert _area(r.polygon_pdf_pts) == pytest.approx(_area(pts), abs=1e-3)


@pytest.mark.parametrize("name", sorted(SPLIT_BOXES))
def test_rotation_reversal_translation_invariance(name):
    pts, ink = _scene(SPLIT_BOXES[name])
    base = collapse_unsupported_rectangular_detours(pts, ink)
    for k in range(len(pts)):
        rot = pts[k:] + pts[:k]
        assert _same_ring(collapse_unsupported_rectangular_detours(rot, ink).polygon_pdf_pts, base.polygon_pdf_pts)
        rev = list(reversed(rot))
        assert _same_ring(collapse_unsupported_rectangular_detours(rev, ink).polygon_pdf_pts, base.polygon_pdf_pts)
    dx, dy = 1234.5, -77.25
    moved = [(x + dx, y + dy) for x, y in pts]
    moved_ink = tuple((a + dx, b + dy, c + dx, d + dy) for a, b, c, d in ink)
    out = collapse_unsupported_rectangular_detours(moved, moved_ink)
    assert _same_ring([(x - dx, y - dy) for x, y in out.polygon_pdf_pts], base.polygon_pdf_pts)


def test_inputs_not_mutated_and_result_deterministic():
    pts, ink = _scene(SPLIT_BOXES["split_every_face"])
    before = (copy.deepcopy(pts), copy.deepcopy(ink))
    a = collapse_unsupported_rectangular_detours(pts, ink)
    b = collapse_unsupported_rectangular_detours(pts, ink)
    assert (pts, ink) == before
    assert a.to_dict() == b.to_dict()


def test_plain_four_vertex_box_still_uses_pass_two():
    pts, ink = _scene([(0, 100), (20, 100), (20, 130), (0, 130)])
    r = collapse_unsupported_rectangular_detours(pts, ink)
    assert _same_ring(r.polygon_pdf_pts, _rect())
    assert "collapsed_unsupported_rectangular_detour" in r.reason_codes
    assert SPLIT_REASON not in r.reason_codes


def test_collinear_helpers():
    assert _collinear_through((0, 0), (5, 0), (10, 0), tol=0.5)
    assert not _collinear_through((0, 0), (15, 0), (10, 0), tol=0.5)      # backtracking spike
    assert not _collinear_through((0, 0), (5, 3), (10, 0), tol=0.5)       # a jog is a corner
    assert not _collinear_through((0, 0), (0.2, 0), (0.3, 0), tol=0.5)    # degenerate span
    ring = [(0, 0), (5, 0), (10, 0), (10, 10), (0, 10)]
    assert _corner_vertex_indices(ring, tol=0.5) == [0, 2, 3, 4]


def test_orthogonal_corner_uses_dominant_direction():
    # A 2x0 piece is horizontal only; a 0x2 piece vertical only; a 1x1 piece is neither.
    assert _orthogonal_corner((0, 0), (2, 0), (5, 3), (5, 20), snap_pt=2.5) == (5, 0)
    assert _orthogonal_corner((0, 0), (0, 2), (3, 5), (20, 5), snap_pt=2.5) == (0, 5)
    assert _orthogonal_corner((0, 0), (1, 1), (5, 3), (5, 20), snap_pt=2.5) is None


def test_genuine_short_face_at_ring_start_is_not_dropped_as_a_closing_duplicate():
    # A painted 2 pt face step (wall thickness change). On main the same ring returned 19996, 20098, 20196 or
    # 20200 pt^2 depending only on the start vertex and direction: a real vertex within the 2.5 pt snap of the
    # start was dropped as a "closing duplicate", sometimes then cutting the step as a corner stub.
    ring = [(0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (-2.0, 100.0), (-2.0, 2.0), (0.0, 2.0)]
    ink = tuple((*ring[i], *ring[(i + 1) % len(ring)]) for i in range(len(ring)))
    assert _area(ring) == pytest.approx(20196.0)
    for k in range(len(ring)):
        for candidate in (ring[k:] + ring[:k], list(reversed(ring[k:] + ring[:k]))):
            out = collapse_unsupported_rectangular_detours(candidate, ink)
            assert _area(out.polygon_pdf_pts) == pytest.approx(20196.0)
            assert out.collapsed_detour_count == 0


@pytest.mark.parametrize("noise", [0.0, 1e-9, 5e-4])
def test_repeated_closing_vertex_is_still_dropped(noise):
    ring = [(0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0), (noise, -noise)]
    out = collapse_unsupported_rectangular_detours(ring, ((0, 0, 200, 0), (200, 0, 200, 100), (200, 100, 0, 100), (0, 100, 0, 0)))
    assert out.original_vertex_count == 4
    assert len(out.polygon_pdf_pts) == 4
