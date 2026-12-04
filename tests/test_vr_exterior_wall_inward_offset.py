"""Exterior wall centrelines sit inside the traced outer face (VR geometry)."""

import fitz
import pytest

from pb_vr_exterior_wall_inward_offset import (
    THICKNESS_MIXED,
    THICKNESS_PROVISIONAL_DEFAULT,
    THICKNESS_SOURCE_APERTURE_SPAN,
    THICKNESS_SOURCE_WALL_BAND,
    authenticated_edge_thickness_pt,
    dark_fill_rect,
    inherit_aperture_span_thickness,
    inward_normal,
    inward_offset_ring_edges,
    merged_thickness_authority,
    signed_ring_area,
)

SQUARE = [(0.0, 0.0), (100.0, 0.0), (100.0, 60.0), (0.0, 60.0)]


@pytest.mark.parametrize("ring", [SQUARE, list(reversed(SQUARE))])
def test_offset_is_inward_for_either_winding_and_mitres_corners(ring):
    edges = inward_offset_ring_edges(ring, [2.0] * 4)
    ends = {p for e in edges for p in e}
    assert ends == {(2.0, 2.0), (98.0, 2.0), (98.0, 58.0), (2.0, 58.0)}
    # consecutive edges meet exactly at the mitred corner
    for i in range(4):
        assert edges[i][1] == edges[(i + 1) % 4][0]


def test_per_edge_offsets_keep_the_traced_face_and_meet_at_corner():
    edges = inward_offset_ring_edges(SQUARE, [1.0, 3.0, 1.0, 3.0])
    assert edges[0] == ((3.0, 1.0), (97.0, 1.0))
    assert edges[1] == ((97.0, 1.0), (97.0, 59.0))


def test_reflex_corner_l_shape():
    ring = [(0, 0), (100, 0), (100, 40), (60, 40), (60, 80), (0, 80)]
    edges = inward_offset_ring_edges(ring, [2.0] * 6)
    # the reflex vertex (60, 40) moves outward-diagonal into the notch side
    assert edges[2][1] == (58.0, 38.0) and edges[3][0] == (58.0, 38.0)


def test_collinear_jog_does_not_explode():
    ring = [(0, 0), (50, 0), (50, 0.3), (100, 0.3), (100, 60), (0, 60)]
    edges = inward_offset_ring_edges(ring, [2.0] * 6)
    for e in edges:
        for p in e:
            assert -1 <= p[0] <= 101 and -1 <= p[1] <= 61


def test_degenerate_ring_fails_closed():
    with pytest.raises(ValueError):
        inward_offset_ring_edges([(0, 0), (1, 0), (2, 0)], [1, 1, 1])


def _bands_along_bottom(depth, pieces):
    return [(a, 0.0, b, depth) for a, b in pieces]


def test_thickness_authenticated_from_flush_inside_band():
    n = inward_normal((0, 0), (100, 0), signed_ring_area(SQUARE))
    assert n == (0.0, 1.0)
    t = authenticated_edge_thickness_pt((0, 0), (100, 0), n, _bands_along_bottom(2.9, [(0, 100)]))
    assert t == pytest.approx(2.9)


def test_band_outside_the_face_or_off_the_face_is_not_evidence():
    n = (0.0, 1.0)
    outside = [(0, -2.9, 100, 0.0)]
    off_face = [(0, 1.5, 100, 4.4)]
    assert authenticated_edge_thickness_pt((0, 0), (100, 0), n, outside) is None
    assert authenticated_edge_thickness_pt((0, 0), (100, 0), n, off_face) is None


def test_low_coverage_abstains_and_diagonal_edges_abstain():
    n = (0.0, 1.0)
    assert authenticated_edge_thickness_pt((0, 0), (100, 0), n, _bands_along_bottom(2.9, [(0, 30)])) is None
    assert authenticated_edge_thickness_pt((0, 0), (50, 50), (0.7, 0.7), [(0, 0, 50, 50)]) is None


def test_weighted_median_depth_prefers_the_dominant_band():
    n = (0.0, 1.0)
    bands = [(0, 0, 80, 2.9), (80, 0, 100, 8.0)]
    assert authenticated_edge_thickness_pt((0, 0), (100, 0), n, bands) == pytest.approx(2.9)


def test_dark_fill_rect_only_accepts_dark_filled_rectangles():
    assert dark_fill_rect({"rect": fitz.Rect(0, 0, 10, 2), "fill": (0, 0, 0)}) == (0, 0, 10, 2)
    assert dark_fill_rect({"rect": fitz.Rect(0, 0, 10, 2), "fill": (1, 1, 1)}) is None
    assert dark_fill_rect({"rect": fitz.Rect(0, 0, 10, 2), "fill": None}) is None
    assert dark_fill_rect("not a row") is None


# aperture spans ---------------------------------------------------------

LINE = [(0, 0), (30, 0), (30, 0.4), (60, 0.4), (60, 0), (100, 0), (100, 60), (0, 60)]


def test_aperture_span_inherits_matching_flank_depth():
    thick = [2.9, None, None, None, 2.9, 2.9, 2.9, 2.9]
    out = inherit_aperture_span_thickness(LINE, thick, 2.0)
    assert out[2] == (pytest.approx(2.9), THICKNESS_SOURCE_APERTURE_SPAN)
    assert out[1] == (None, None) and out[3] == (None, None)  # 0.4 pt jogs are below wall length


def test_aperture_span_abstains_on_disagreeing_or_missing_flank():
    disagree = [2.9, None, None, None, 6.0, 2.9, 2.9, 2.9]
    assert inherit_aperture_span_thickness(LINE, disagree, 2.0)[2] == (None, None)
    missing = [None, None, None, None, 2.9, 2.9, 2.9, 2.9]
    assert inherit_aperture_span_thickness(LINE, missing, 2.0)[2] == (None, None)


def test_aperture_span_abstains_at_a_corner():
    ring = [(0, 0), (40, 0), (100, 0), (100, 60), (0, 60)]
    thick = [None, None, 2.9, 2.9, 2.9]  # edge 1 is flanked by a corner on the right
    out = inherit_aperture_span_thickness(ring, thick, 2.0)
    assert out[0] == (None, None) and out[1] == (None, None)


def test_merged_authority_never_launders_a_default():
    assert merged_thickness_authority([THICKNESS_SOURCE_WALL_BAND, THICKNESS_SOURCE_APERTURE_SPAN]) == THICKNESS_SOURCE_WALL_BAND
    assert merged_thickness_authority([THICKNESS_PROVISIONAL_DEFAULT]) == THICKNESS_PROVISIONAL_DEFAULT
    assert merged_thickness_authority([THICKNESS_SOURCE_WALL_BAND, THICKNESS_PROVISIONAL_DEFAULT]) == THICKNESS_MIXED
    assert merged_thickness_authority(["", ""]) == ""
