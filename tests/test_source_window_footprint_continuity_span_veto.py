"""A window continuity bridge never spans a solid native wall fill.

Two structurally different detector paths are covered: the paired-chevron
witness with an orthogonal jamb host, and the label + parallel frame-line
fallback. Each has a positive control (a real aperture still bridges).
"""
import fitz

from pb_source_window_footprint_continuity import (
    detect_exterior_window_footprint_bridges,
)

LAYER = "Enclosure_WallExternal"


def _wall(bounds, *, layer=LAYER):
    return {"rect": fitz.Rect(*bounds), "layer": layer, "fill": (0.0, 0.0, 0.0), "items": ()}


def _line(a, b, *, layer=LAYER):
    return {
        "rect": fitz.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])),
        "layer": layer,
        "fill": None,
        "items": (("l", fitz.Point(*a), fitz.Point(*b)),),
    }


# ---- paired chevron, orthogonal jamb host --------------------------------

def _chevron_layout(*, solid_in_span):
    drawings = [
        _wall((0, 0, 2.5, 40)),          # 0 vertical jamb wall (orthogonal host)
        _wall((120, 36, 130, 38.5)),     # 1 right host in the horizontal band
    ]
    if solid_in_span:
        drawings.append(_wall((90, 36, 95, 38.5)))   # full-thickness wall inside the span
        tip = (95, 36)                   # outline corner of that fill reads as a chevron
        drawings += [_line(tip, (90, 36)), _line(tip, (95, 38.3))]
    else:
        tip = (60, 37)
        drawings += [_line(tip, (62, 37.5)), _line(tip, (62, 36.5))]
    words = [(60, 44, 66, 48, "WIN")]
    return drawings, words


def test_chevron_bridge_vetoed_by_solid_wall_when_first_host_is_orthogonal():
    drawings, words = _chevron_layout(solid_in_span=True)
    assert detect_exterior_window_footprint_bridges(drawings, words) == ()


def test_chevron_bridge_positive_control_with_open_span():
    drawings, words = _chevron_layout(solid_in_span=False)
    bridges = detect_exterior_window_footprint_bridges(drawings, words)
    assert [(b.left_host_path_id, b.right_host_path_id) for b in bridges] == [(0, 1)]


# ---- label + parallel frame-line fallback ------------------------------

def _frame_layout(*, solid_in_span):
    drawings = [
        _wall((0, 0, 2.5, 40)),          # 0 vertical jamb wall
        _wall((52, 36, 60, 38.5)),       # 1 right host
        _line((2.5, 36), (52, 36)),      # 2 frame / outline line along the band face
    ]
    if solid_in_span:
        drawings.append(_wall((2.5, 36, 50, 38.5)))  # 3 solid wall the line outlines
    words = [(20, 42, 26, 46, "WIN")]
    return drawings, words


def test_frame_line_bridge_vetoed_by_solid_wall_inside_span():
    drawings, words = _frame_layout(solid_in_span=True)
    assert not [
        b for b in detect_exterior_window_footprint_bridges(drawings, words)
        if (b.left_host_path_id, b.right_host_path_id) == (0, 1)
    ]


def test_frame_line_bridge_positive_control_with_open_span():
    drawings, words = _frame_layout(solid_in_span=False)
    bridges = detect_exterior_window_footprint_bridges(drawings, words)
    assert [(b.left_host_path_id, b.right_host_path_id) for b in bridges] == [(0, 1)]


def test_sash_narrower_than_band_does_not_veto_frame_line_bridge():
    drawings, words = _frame_layout(solid_in_span=False)
    drawings.append(_wall((20, 36.9, 30, 37.6)))     # thin sash fill, not full band
    bridges = detect_exterior_window_footprint_bridges(drawings, words)
    assert [(b.left_host_path_id, b.right_host_path_id) for b in bridges] == [(0, 1)]
