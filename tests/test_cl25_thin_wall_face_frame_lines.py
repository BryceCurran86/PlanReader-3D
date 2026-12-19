"""CL25: thin glazing frame lines on a wall's own faces close a room; fixture lines do not."""
from __future__ import annotations

from types import SimpleNamespace as P

from shapely.geometry import box

from pb_residential_ingestion_suite import _thin_wall_face_frame_lines

DARK = (0.1, 0.1, 0.1)


def _line(x0, y0, x1, y1, width=0.24, color=DARK):
    return {"color": color, "width": width, "dashes": "[] 0", "items": [("l", P(x=x0, y=y0), P(x=x1, y=y1))]}


# A vertical wall 4.2 pt thick: faces at x=100 and x=104.2, running y=0..50.
BARS = [box(100.0, 0.0, 104.2, 50.0), box(100.0, 150.0, 104.2, 200.0)]


def test_paired_frame_lines_on_wall_faces_are_admitted():
    drw = [_line(100.0, 50.0, 100.0, 150.0), _line(104.2, 50.0, 104.2, 150.0)]
    assert _thin_wall_face_frame_lines(drw, BARS) == {(0, 0), (1, 0)}


def test_unpaired_or_off_face_or_light_lines_are_rejected():
    drw = [
        _line(100.0, 60.0, 100.0, 140.0),               # on face, no partner, touches no wall
        _line(130.0, 50.0, 130.0, 150.0),               # bench front: not on a wall face
        _line(134.2, 50.0, 134.2, 150.0),               # its "partner" is also off-face
        _line(104.2, 60.0, 104.2, 140.0, color=(0.5, 0.5, 0.5)),  # grey furniture line
        _line(104.2, 60.0, 104.2, 140.0, width=0.12),   # hairline
    ]
    assert _thin_wall_face_frame_lines(drw, BARS) == set()


def test_swing_arc_gives_both_axis_radii_as_doorway_chord_candidates():
    import math

    from pb_residential_ingestion_suite import _swing_doorway_chords

    # 820 mm quarter-circle swing at 1:100 (35.2778 mm/pt), hinge at (200, 300).
    r = 820.0 / 35.277778
    pts = [(200.0 + r * math.cos(math.radians(a)), 300.0 - r * math.sin(math.radians(a))) for a in range(0, 91, 5)]
    items = [("l", P(x=a[0], y=a[1]), P(x=b[0], y=b[1])) for a, b in zip(pts, pts[1:])]
    drw = [{"color": (0, 0, 0), "width": 0.24, "dashes": "[] 0", "fill": None, "items": items}]
    chords = _swing_doorway_chords(drw, 35.277778)
    ends = sorted((round(c[2] - c[0], 1), round(c[3] - c[1], 1)) for c in chords)
    assert ends == sorted([(round(r, 1), 0.0), (0.0, round(-r, 1))])


def test_one_sided_face_line_is_admitted_only_when_an_end_touches_a_wall():
    # Single face line across a doorway, starting at the wall bar's end (y=50).
    on_face_touching = [_line(104.2, 50.0, 104.2, 80.0)]
    assert _thin_wall_face_frame_lines(on_face_touching, BARS) == {(0, 0)}
    # Same face level but floating clear of every wall.
    on_face_floating = [_line(104.2, 70.0, 104.2, 120.0)]
    assert _thin_wall_face_frame_lines(on_face_floating, BARS) == set()


def test_solid_grey_wall_fills_are_walls_and_blobs_are_not():
    from pb_residential_ingestion_suite import _solid_wall_fill_polygons

    def fill(pts, lum=0.25):
        items = [("l", P(x=a[0], y=a[1]), P(x=b[0], y=b[1])) for a, b in zip(pts, pts[1:] + pts[:1])]
        return {"type": "f", "fill": (lum, lum, lum), "color": None, "width": 0, "items": items}

    mm = 35.277778
    t = 110.0 / mm  # 110 mm wall
    wall = fill([(0, 0), (100, 0), (100, t), (0, t)])
    ell = fill([(0, 0), (100, 0), (100, t), (t, t), (t, 80), (0, 80)])
    blob = fill([(200, 200), (260, 200), (260, 260), (200, 260)])        # 2.1 m square
    light = fill([(0, 300), (100, 300), (100, 300 + t), (0, 300 + t)], lum=0.6)
    polys = _solid_wall_fill_polygons([wall, ell, blob, light], mm, 1190.0, 842.0)
    assert len(polys) == 2


def test_hairline_counts_only_across_a_gap_in_the_wall():
    grey = (0.25, 0.25, 0.25)
    window = [_line(100.0, 50.0, 100.0, 150.0, 0.099, grey), _line(104.2, 50.0, 104.2, 150.0, 0.099, grey)]
    outline = [_line(100.0, 0.0, 100.0, 50.0, 0.099, grey), _line(104.2, 0.0, 104.2, 50.0, 0.099, grey)]
    assert _thin_wall_face_frame_lines(window + outline, BARS) == {(0, 0), (1, 0)}
    # Lines of normal weight keep their existing behaviour, and a fainter line is never a window.
    assert _thin_wall_face_frame_lines([_line(100.0, 0.0, 100.0, 50.0), _line(104.2, 0.0, 104.2, 50.0)], BARS)
    assert not _thin_wall_face_frame_lines([_line(100.0, 50.0, 100.0, 150.0, 0.099, (0.5,) * 3)], BARS)


def test_small_solid_block_is_wall_only_when_flush_against_a_wall():
    from pb_residential_ingestion_suite import _solid_wall_fill_polygons

    def fill(x0, y0, x1, y1):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        items = [("l", P(x=a[0], y=a[1]), P(x=b[0], y=b[1])) for a, b in zip(pts, pts[1:] + pts[:1])]
        return {"type": "f", "fill": (0.25,) * 3, "color": None, "width": 0, "items": items}

    mm, t = 35.277778, 4.2
    wall, end, jamb = fill(0, 0, 100, t), fill(100, 0, 104, t), fill(104, 0, 105.1, t)
    loose, corner = fill(130, 0, 134, t), fill(-4, t, 0, t + 4)  # clear of the wall; touching at one point
    got = {q.bounds for q in _solid_wall_fill_polygons([jamb, end, wall, loose, corner], mm, 1190.0, 842.0)}
    assert got == {(0, 0, 100, t), (100, 0, 104, t), (104, 0, 105.1, t)}
    assert not _solid_wall_fill_polygons([end, jamb, loose], mm, 1190.0, 842.0)
