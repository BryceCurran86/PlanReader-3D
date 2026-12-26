"""Walls filled and outlined in one stroke: their doors and windows are the gaps between them that something is drawn in."""
import fitz

from pb_residential_ingestion_suite import _solid_wall_fill_polygons
from pb_residential_wall_gap_openings import gaps_between_solid_walls

MM = 25.4 / 72 * 100
PT = 1 / MM


def plan(glass=True, stroke=True):
    page = fitz.open().new_page(width=600, height=600)
    black = (0, 0, 0)
    for x0, y0, x1, y1 in ((0, 0, 2000, 150), (3000, 0, 6000, 150), (0, 150, 150, 4000), (5850, 150, 6000, 4000), (0, 4000, 6000, 4150)):
        page.draw_rect(fitz.Rect(100 + x0 * PT, 100 + y0 * PT, 100 + x1 * PT, 100 + y1 * PT), color=black if stroke else None, fill=black, width=0.5)
    if glass:
        for y in (50, 100):
            page.draw_line((100 + 2000 * PT, 100 + y * PT), (100 + 3000 * PT, 100 + y * PT), color=(0.5, 0.5, 0.5), width=0.25)
    return page.get_drawings()


def test_outlined_fills_are_walls_where_no_plain_fill_is():
    assert len(_solid_wall_fill_polygons(plan(), MM, 600, 600)) == 5
    assert len(_solid_wall_fill_polygons(plan(stroke=False), MM, 600, 600)) == 5


def test_a_window_is_a_gap_with_glass_in_it():
    ink = plan()
    (window,) = gaps_between_solid_walls(_solid_wall_fill_polygons(ink, MM, 600, 600), ink, [], mm_per_pt=MM)
    assert window["gap_kind"] == "glazed" and abs(window["gap_width_mm"] - 1000) < 15


def test_an_empty_gap_is_left_alone():
    ink = plan(glass=False)
    assert gaps_between_solid_walls(_solid_wall_fill_polygons(ink, MM, 600, 600), ink, [], mm_per_pt=MM) == []
