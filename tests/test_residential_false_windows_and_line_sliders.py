"""Solid wall along a would-be window, single-line sliding doors, and a sheet with two outlines."""
import fitz
from shapely.geometry import Polygon, box

from pb_residential_opening_heights import OpeningHeightReader
from pb_residential_sliding_panels import leaves_between_solid_walls
from pb_residential_wall_gap_openings import backed_by_solid_wall

MM = 35.2778          # 1:100


def test_a_window_is_not_backed_by_solid_wall():
    between = [box(0, 0, 40, 7), box(80, 0, 120, 7)]
    assert not backed_by_solid_wall((40, 0, 80, 7), between, MM)
    assert backed_by_solid_wall((40, 0, 80, 7), [*between, box(38, 7, 82, 14)], MM)          # a bench against a wall
    assert not backed_by_solid_wall((40, 0, 80, 7), [*between, box(40, 7, 60, 14)], MM)      # a pier beside half of it


WALLS = [box(0, 0, 40, 7), box(112, 0, 160, 7)]
LEAVES = [(0, 5.0, 41.0, 66.0), (0, 3.3, 62.0, 87.0), (0, 1.6, 83.0, 108.0)]


def test_lapping_single_lines_between_two_solid_walls_are_a_sliding_door():
    (door,) = leaves_between_solid_walls(LEAVES, WALLS, mm_per_pt=MM)
    assert (door["opening_category"], door["panel_count"], door["bounds_pdf_pts"]) == ("sliding_door", 3, [40, 0, 112, 7])
    robe = leaves_between_solid_walls(LEAVES, WALLS, mm_per_pt=MM, words=[(70, 12, 84, 18, "robe")])
    assert robe[0]["opening_category"] == "robe_slider"


def test_lines_with_no_wall_at_an_end_or_glass_right_across_are_not():
    assert leaves_between_solid_walls(LEAVES, WALLS[:1], mm_per_pt=MM) == []
    assert leaves_between_solid_walls(LEAVES[:1], WALLS, mm_per_pt=MM) == []
    glass = [(0, 2.5, 40.0, 112.0), (0, 4.5, 40.0, 112.0)]
    assert leaves_between_solid_walls([*LEAVES, *glass], WALLS, mm_per_pt=MM) == []
    outside = [(a, level + 9, lo, hi) for a, level, lo, hi in LEAVES]
    assert leaves_between_solid_walls(outside, WALLS, mm_per_pt=MM) == []


def test_openings_go_to_the_outline_they_stand_in():
    ring = lambda x: [[x, 0], [x + 100, 0], [x + 100, 80], [x, 80]]
    opening = lambda i, x: {"opening_id": i, "bounds_pdf_pts": [x, 76, x + 20, 80]}
    report = {"status": "CANDIDATE", "page_index": 0, "mm_per_pt": MM, "openings": [opening("a", 20), opening("b", 320)],
              "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring(0), "other_outer_rings_pdf_pts": [ring(300)]}}
    rows, stacked = OpeningHeightReader(None, [report], {}, {})._plans()
    assert [[o["opening_id"] for o in r["openings"]] for r in rows] == [["a"], ["b"]] and not stacked
    assert rows[1]["ring"].equals(Polygon(ring(300)))


def test_painted_walls_read_the_same_when_the_sheet_has_been_turned():
    """A sheet turned to read angled walls carries plain pairs, not PDF points; it used to stop the whole page."""
    from pb_residential_wall_gap_openings import walls_as_painted

    corners = [(0.0, 0.0), (100.0, 0.0), (100.0, 6.0), (0.0, 6.0)]
    lines = [("l", corners[k], corners[(k + 1) % 4]) for k in range(4)]
    assert [round(w.area) for w in walls_as_painted([{"fill": (0, 0, 0), "rect": (0, 0, 100, 6), "items": lines}], mm_per_pt=35.28)] == [600]


def test_a_window_set_back_in_a_thick_outer_wall_is_an_outside_window():
    from shapely.geometry import box

    from pb_residential_opening_rules import _place_on_outer_wall

    home, mm = box(0, 0, 300, 200), 35.28
    row = {"opening_category": "window", "bounds_pdf_pts": [2.3, 50, 7, 70], "wall_location": "internal", "adjacent_room_ids": ["a", "b"]}
    _place_on_outer_wall(row, home, [], mm)
    assert row["wall_location"] == "external"
    inside = {"opening_category": "window", "bounds_pdf_pts": [40, 50, 44, 70], "wall_location": "internal"}
    _place_on_outer_wall(inside, home, [], mm)
    assert inside["wall_location"] == "internal"


def test_a_gap_in_a_thin_wall_along_a_named_robe_is_the_robe_door():
    from pb_residential_sliding_panels import robe_beside

    word = (40, 8, 60, 14, "robe")
    assert robe_beside([0, 0, 85, 2.7], [word], mm_per_pt=35.28) == "robe"
    assert robe_beside([0, 0, 85, 7.0], [word], mm_per_pt=35.28) is None          # an outside wall's thickness: a window
    assert robe_beside([0, 0, 85, 2.7], [(40, 30, 60, 36, "robe")], mm_per_pt=35.28) is None
