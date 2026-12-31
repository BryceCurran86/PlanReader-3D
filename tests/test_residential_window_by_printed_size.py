"""A window known by the size printed at it, "AW 10/06", and a frame of that width drawn between two lines across the wall."""
import fitz
import pytest

from pb_residential_sliding_panels import window_of_printed_size_between_jambs

MM = 10.0                       # millimetres to a point


def line(x0, y0, x1, y1, ink=0.7):
    return {"type": "s", "color": (ink,) * 3, "fill": None, "width": 0.24, "dashes": "[] 0", "rect": fitz.Rect(x0, y0, x1, y1).normalize(),
            "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))]}


def frame(x0, x1, y=100):
    return [line(x0, y, x0, y + 20), line(x1, y, x1, y + 20), *(line(x0, y + k, x1, y + k) for k in (0, 10, 14))]


def tag(size="10/06", name="AW", x=130, y=80):
    return [(x - 15, y, x - 3, y + 8, name), (x, y, x + 20, y + 8, size), (x + 22, y, x + 30, y + 8, "opq")]


def read(drawings, words, **kw):
    return window_of_printed_size_between_jambs(drawings, words, mm_per_pt=MM, **kw)


def test_a_frame_as_wide_as_the_size_printed_beside_it_is_that_window():
    (w,) = read(frame(100, 160), tag())
    assert (w["opening_category"], w["label"], w["width_mm"], w["height_mm"], w["gap_width_mm"]) == ("window", "10/06 AW", 600.0, 1000.0, 600.0)
    assert w["bounds_pdf_pts"] == [100, 100, 160, 120]


@pytest.mark.parametrize("drawings, words", [
    (frame(100, 180), tag()),                                    # drawn wider than the size printed
    (frame(100, 160)[:3], tag()),                                # one line between the jambs: a gap, no glass
    (frame(100, 160)[2:], tag()),                                # no lines across the wall
    (frame(100, 160, y=300), tag()),                             # not beside its size
    (frame(100, 160), tag(name="SD")),                           # a door's size
    (frame(100, 160), [(130, 80, 150, 88, "10/06")]),            # a date, or a ratio: nothing names it
])
def test_nothing_is_taken_that_does_not_agree(drawings, words):
    assert read(drawings, words) == []


def test_a_window_read_already_is_left_alone():
    assert read(frame(100, 160), tag(), taken=[(98, 100, 165, 120)]) == []
