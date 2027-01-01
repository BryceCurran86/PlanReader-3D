"""Windows laid over the wall in a colour of their own, and cavity doors drawn half out of their pocket. 1 pt is 50 mm."""
import fitz
import pytest

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_openings_in_plain_pen import cavity_doors_half_open, coloured_boxes_over_walls
from pb_residential_room_cells import spelled_out

MM = 50.0
WALL = [(0.72, 1, 100.0, 0.0, 200.0, 0), (0.72, 1, 101.8, 0.0, 200.0, 1)]                 # two faces 90 mm apart, running down the sheet


def _box(x0=99.6, x1=102.4, y0=40.0, y1=76.0, color=(1.0, 0.0, 1.0)):
    line = lambda a, b: {"color": color, "width": 0.72, "dashes": "[] 0", "items": [("l", fitz.Point(*a), fitz.Point(*b))]}
    return [line((x0, y0), (x0, y1)), line((x1, y0), (x1, y1)), line((x0, y0), (x1, y0)), line((x0, y1), (x1, y1))]


def _word(text, x=90.0, y=58.0):
    return (x - 5, y - 3, x + 5, y + 3, text)


def _read(drawings=None, segs=WALL, words=(_word("W1"),)):
    return [(o["label"], o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in
            coloured_boxes_over_walls(_box() if drawings is None else drawings, segs, list(words), mm_per_pt=MM)]


def test_a_tagged_box_in_its_own_colour_over_both_faces_is_the_opening():
    assert _read() == [("W1", "window", 1800.0, 90.0)]
    assert _read(words=[_word("SLD1")]) == [("SLD1", "sliding_door", 1800.0, 90.0)]


@pytest.mark.parametrize("how", [
    {"words": ()}, {"words": [_word("W1", y=90.0)]}, {"words": [_word("SKL")]},             # no tag beside it, or not an opening's
    {"drawings": _box(color=(0.5, 0.5, 0.5))}, {"drawings": _box(x0=60.0, x1=62.8)},          # furniture in grey; a box off the wall
    {"segs": WALL[:1]}, {"segs": [(0.72, 1, 100.0, 0.0, 50.0, 0), (0.72, 1, 101.8, 0.0, 50.0, 1)]},
])
def test_anything_less_is_not(how):
    assert _read(**how) == []


# a pocket from 30 to 60, its end drawn across at 30; the leaf stands from 20 to 36; the door shuts against the jamb at 14
POCKET = [(0.72, 0, 10.0, 30.0, 60.0, 0), (0.72, 0, 11.8, 30.0, 60.0, 1), (0.72, 1, 30.0, 9.7, 12.1, 2), (0.72, 1, 14.0, 9.7, 12.1, 3),
          (0.72, 0, 10.5, 20.0, 36.0, 4), (0.72, 0, 11.3, 20.0, 36.0, 5)]


def test_a_leaf_half_out_of_its_pocket_is_a_cavity_door():
    got = cavity_doors_half_open(POCKET, mm_per_pt=MM)
    assert [(o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in got] == [("cavity_slider", 800.0, 90.0)]


@pytest.mark.parametrize("without", [(0,), (2,), (3,), (4,)])
def test_every_part_of_it_is_needed(without):
    assert cavity_doors_half_open([s for s in POCKET if s[5] not in without], mm_per_pt=MM) == []


def test_a_wall_running_on_through_the_doorway_is_no_doorway():
    assert cavity_doors_half_open([*POCKET, (0.72, 0, 10.0, 0.0, 30.0, 6)], mm_per_pt=MM) == []


def test_a_laundry_printed_short_is_a_laundry():
    for short in ("LAUN", "LAUND", "LAUNDRY"):
        assert _OUTLINED_ROOM_RE.fullmatch(short) and spelled_out(short) == "LAUNDRY"
    assert not _OUTLINED_ROOM_RE.search("LAUNCH")
