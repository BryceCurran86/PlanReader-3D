"""Windows, outlines and hollow walls on a plan that was a picture."""
import numpy as np
import pytest

import pb_residential_picture_frames as F
import pb_residential_scan_redraw as R
from pb_residential_wall_gap_openings import SCAN_TAGS

MM = 20.0                      # a big picture of a small house: 20 mm to a point


def wall(axis, level, lo, hi, pen=1.5):
    return (pen, axis, level, lo, hi, 0)


def window(lo=100.0, hi=190.0):
    """A level wall 10 points thick from 0 to 300 with a window in it, drawn with one line of glass in the middle."""
    return [wall(0, y, 0, lo) for y in (0.0, 10.0)] + [wall(0, y, hi, 300) for y in (0.0, 10.0)] + [wall(1, x, 0, 10) for x in (lo, hi)] \
        + [wall(0, y, lo, hi, 0.4) for y in (0.0, 5.0, 10.0)]


def found(segments, words=(), **kw):
    return F.frames_in_redrawn_walls(segments, mm_per_pt=MM, words=words, tags=SCAN_TAGS, **kw)


def test_a_window_is_known_by_its_frame_and_named_by_its_tag():
    [plain] = found(window())
    assert plain["gap_width_mm"] == pytest.approx(1800, abs=40) and plain["label"] is None and plain["opening_category"] == "window"
    [named] = found(window(), words=[(140, 20, 150, 26, "SD4")])
    assert named["label"] == "SD4" and named["opening_category"] == "sliding_door"


def test_a_glass_door_may_start_at_the_corner_of_the_house():
    corner = [s for s in window(0.0, 90.0) if s[4] > 0] + [wall(1, 0.0, -100, 10), wall(1, -10.0, -100, 10)]
    [door] = found(corner)
    assert door["gap_width_mm"] == pytest.approx(1800, abs=250)


def test_a_shelf_between_two_cross_walls_is_not_a_window():
    shelf = [wall(1, x, -200, 200) for x in (0.0, 100.0)] + [wall(0, y, 0, 100, 0.4) for y in (0.0, 5.0, 10.0)]
    assert not found(shelf)


def test_a_door_slid_into_its_wall_is_not_a_window():
    pocket = window() + [wall(0, y, 100, 190) for y in (-1.5, 11.5)]
    assert not found(pocket)


def test_an_opening_already_read_is_not_read_again():
    assert not found(window(), taken=[(100.0, 0.0, 190.0, 10.0)])


def room(x0, y0, x1, y1, name="BED 1"):
    return {"polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "display_name": name, "role": "named_region"}


def test_a_broken_outside_wall_gives_way_to_the_rooms_it_goes_round():
    nothing = {"status": "ABSTAINED", "reason": "wall_faces_do_not_close"}
    rooms = [room(10, 10, 200, 200), room(210, 10, 400, 200, "LIVING"), room(10, 300, 400, 600, "ALFRESCO")]
    out = F.outline_round_the_rooms(nothing, [], [], rooms, mm_per_pt=MM)
    assert out["status"] == "CANDIDATE" and out["bbox_m"] == [pytest.approx(7.8, abs=0.1), pytest.approx(3.8, abs=0.1)]       # not out round the alfresco
    assert F.outline_round_the_rooms(nothing, [], [], rooms[:1], mm_per_pt=5.0) is nothing                                       # one small room is no house
    traced = {"status": "CANDIDATE"}
    assert F.outline_round_the_rooms(traced, [], [], rooms, mm_per_pt=MM) is traced


def test_an_untagged_frame_away_from_every_room_goes():
    far, near = ({"bounds_pdf_pts": [x, 0, x + 50, 8], "evidence_basis": "frame_drawn_in_the_wall_of_a_picture", "label": None} for x in (900, 50))
    tagged = dict(far, label="W1")
    assert F.openings_by_the_rooms([far, near, tagged], [room(10, 10, 200, 200)], mm_per_pt=MM) == [near, tagged]


def picture(paint):
    grey = np.full((400, 600), 255, np.uint8)
    paint(grey)
    return (grey < 128).astype(np.uint8), grey


def test_a_wall_drawn_hollow_with_a_heavy_pen_is_not_filled_in():
    def hollow(g):
        g[100:128, 50:550] = 0
        g[107:121, 57:543] = 255
    rings, keep, _close = R.filled_walls(*picture(hollow))
    assert not rings and not keep.any()


def test_a_room_ringed_by_solid_walls_is_not_filled_with_them():
    import cv2

    def ring(g):
        g[50:350, 50:550] = 0
        g[70:330, 70:530] = 255
    ink, grey = picture(ring)
    rings, _keep, _close = R.filled_walls(ink, grey)
    painted = np.zeros_like(ink)
    for points, _tone, part in rings:
        if part != "face":
            cv2.fillPoly(painted, [np.round(points).astype(np.int32)], 1)
    assert not painted[80:320, 80:520].any() and painted[60, 300] and painted[200, 60] and painted[340, 300] and painted[200, 540]
    assert sum(part == "face" for *_r, part in rings) == 2                     # the outer face and the inner face, each whole
