"""Balconies and decks on apartment floors: areas printed beside the name, and edges drawn a wall away from the unit's inner face."""
import pytest

from pb_residential_outdoor_edges import outdoors_with_printed_areas, with_outdoors_closed_by_drawn_edges
from pb_residential_takeoff_schedule import build_takeoff_schedule
from pb_residential_wall_envelope import DWELLING_SHADES_BASIS

MM = 35.277778
M = 1000.0 / MM
RING = [[100, 100], [100 + 10 * M, 100], [100 + 10 * M, 100 + 8 * M], [100, 100 + 8 * M]]
WALL = {"status": "CANDIDATE", "outer_ring_pdf_pts": RING, "basis": DWELLING_SHADES_BASIS}


def _w(x, y, text, block):
    return (x, y, x + 5.0 * len(text), y + 7, text, block, 0, 0)


def _balcony(x, y, area, block):
    out = [_w(x, y, "BALCONY", block)]
    return out + ([(x + 5, y + 12, x + 15, y + 19, area, block + 1, 0, 0), (x + 17, y + 12, x + 27, y + 19, "m²", block + 1, 0, 1)] if area else [])


def _read(words, regions=()):
    return outdoors_with_printed_areas(words, regions, WALL, mm_per_pt=MM)


def test_printed_balcony_areas_are_added_up_and_one_printed_twice_counts_once():
    east = 100 + 11 * M
    words = _balcony(east, 150, "22", 1) + _balcony(east, 150, "22", 5) + _balcony(east, 250, "10.5", 9) + _balcony(east, 320, None, 13)
    assert _read(words) == {"names": ["BALCONY"], "m2": 32.5, "printed": 2, "without": 1}


def test_a_balcony_that_was_read_or_belongs_to_another_building_is_left_out():
    east = 100 + 11 * M
    read = {"polygon_pdf_pts": [[east - 5, 140], [east + 60, 140], [east + 60, 180], [east - 5, 180]]}
    assert _read(_balcony(east, 150, "22", 1), [read]) is None
    assert _read(_balcony(100 + 30 * M, 150, "22", 1)) is None
    assert _read(_balcony(east, 150, None, 1)) is None


@pytest.mark.parametrize("without,status", [(0, "Measured"), (2, "Needs review")])
def test_the_total_waits_while_any_balcony_prints_no_area(without, status):
    row = next(r for r in build_takeoff_schedule({}, unread_rooms=["BALCONY"], printed_outdoors={"names": ["BALCONY"], "m2": 32.5, "printed": 2, "without": without})["rows"]
               if r["key"] == "outdoor_floor")
    assert (row["quantity"], row["status"]) == (32.5, status) and ("no area" in row["note"]) is bool(without)


def test_a_deck_a_wall_away_from_the_unit_closes_only_where_the_line_runs_along_the_inner_face():
    import fitz
    page = fitz.open().new_page(width=700, height=600)
    x = 100 + 10 * M + 0.25 * M
    page.draw_rect(fitz.Rect(x, 150, x + 2 * M, 150 + 4 * M), color=(0, 0, 0), width=0.5)
    for a, b in (((100 + 10 * M, 150), (x, 150)), ((100 + 10 * M, 150 + 4 * M), (x, 150 + 4 * M))):
        page.draw_line(a, b, color=(0, 0, 0), width=0.5)
    rooms = lambda basis: with_outdoors_closed_by_drawn_edges([], [("DECK", x + M, 150 + 2 * M)], page.get_drawings(), {**WALL, "basis": basis}, mm_per_pt=MM)
    assert [r["display_name"] for r in rooms(DWELLING_SHADES_BASIS)] == ["DECK"]
    assert rooms(DWELLING_SHADES_BASIS)[0]["area_m2"] == pytest.approx(8.0, abs=0.1)
