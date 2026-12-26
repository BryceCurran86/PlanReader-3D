"""Sliding doors drawn open inside their wall that shut against a wall standing across, and the slim post between two panels."""
import fitz
import pytest

from pb_residential_room_cells import wall_cells
from pb_residential_wall_gap_openings import sliders_out_of_a_pocket

MM = 25.4 / 72 * 100
PT = 1 / MM


def found(*, leaf=1000, opening=880, across=True, both_faces=True, run_on=False, turned=False):
    page = fitz.open().new_page(width=600, height=600)

    def line(x0, y0, x1, y1, w):
        if turned:
            x0, y0, x1, y1 = y0, x0, y1, x1
        page.draw_line((200 + x0 * PT, 200 + y0 * PT), (200 + x1 * PT, 200 + y1 * PT), width=w)

    for y in ((0, 110) if both_faces else (0,)):
        line(0, y, 1500, y, 1.08)                              # the wall the leaf slides into
    line(1500, 0, 1500, 110, 1.08)
    if across:
        for x in (-opening, -opening - 110):
            line(x, -1000, x, 1000, 1.08)
    if run_on:
        line(-opening, 0, 0, 0, 1.08)
    for y in (35, 75):
        line(-50, y, leaf - 50, y, 0.12)
    for x in (-50, leaf - 50):
        line(x, 35, x, 75, 0.12)
    return sliders_out_of_a_pocket(page.get_drawings(), mm_per_pt=MM, wall_stroke_pt=0.7)


@pytest.mark.parametrize("turned", [False, True])
def test_a_leaf_in_its_pocket_is_a_door_across_to_the_next_wall(turned):
    (door,) = found(turned=turned)
    assert door["gap_kind"] == "cavity_slider" and door["gap_width_mm"] == pytest.approx(880, abs=5)
    assert door["axis"] == ("vertical" if turned else "horizontal")


@pytest.mark.parametrize("change", [{"across": False}, {"both_faces": False}, {"run_on": True}, {"opening": 1600}])
def test_a_shelf_a_bench_or_a_leaf_that_would_not_fit_is_not(change):
    assert found(**change) == []


@pytest.mark.parametrize("post,rooms", [(150, 1), (600, 0)])
def test_only_a_slim_post_between_two_panels_is_closed(post, rooms):
    page = fitz.open().new_page(width=600, height=600)
    w, h = 6000 * PT, 4000 * PT
    page.draw_line((100, 100), (100, 100 + h), width=1.08), page.draw_line((100 + w, 100), (100 + w, 100 + h), width=1.08)
    page.draw_line((100, 100 + h), (100 + w, 100 + h), width=1.08)
    a, b = 100 + w / 2 - post * PT / 2, 100 + w / 2 + post * PT / 2
    panels = [{"axis": "horizontal", "bounds_pdf_pts": [100, 97, a, 100]}, {"axis": "horizontal", "bounds_pdf_pts": [b, 97, 100 + w, 100]}]
    assert len(wall_cells(page.get_drawings(), panels, mm_per_pt=MM, wall_stroke_pt=0.7)) == rooms
