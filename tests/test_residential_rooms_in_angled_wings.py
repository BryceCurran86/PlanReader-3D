"""Rooms of an apartment floor whose solid grey walls run at an angle."""
import math

import pytest
from shapely.geometry import Polygon

from pb_residential_room_cells import printed_room_names, rooms_between_painted_walls, spelled_out
from pb_residential_shaded_floor_outline import BASIS, crossed_boxes

MM = 35.28


def turned(points, deg=30.0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s + 300, x * s + y * c) for x, y in points]


def slab(x0, y0, x1, y1):
    return Polygon(turned([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))


# two rooms, 200 x 150 and 100 x 150 pt inside, side by side with a door between them
WALLS = [slab(0, 0, 312, 4), slab(0, 154, 312, 158), slab(0, 0, 4, 158), slab(308, 0, 312, 158), slab(204, 0, 208, 60), slab(204, 85, 208, 158)]
DOOR = {"axis": "angled", "opening_category": "door", "corners_pdf_pts": turned([(204, 60), (208, 60), (208, 85), (204, 85)]), "bounds_pdf_pts": [0, 0, 1, 1]}
OUTLINE = {"status": "CANDIDATE", "basis": BASIS, "outer_ring_pdf_pts": turned([(0, 0), (312, 0), (312, 158), (0, 158)])}
LEFT_OVER = {"region_id": "left", "labels": ["LIVING"], "display_name": "LIVING", "role": "named_region", "area_m2": 57.0,
             "polygon_pdf_pts": turned([(4, 4), (308, 4), (308, 154), (4, 154)])}


def rooms(openings, basis=BASIS):
    return rooms_between_painted_walls(dict(OUTLINE, basis=basis), [LEFT_OVER], WALLS, openings, [], mm_per_pt=MM)


def test_an_angled_door_parts_the_two_rooms_it_stands_between():
    m2 = (MM / 1000) ** 2
    assert sorted(r["area_m2"] for r in rooms([DOOR])) == pytest.approx([100 * 150 * m2, 200 * 150 * m2], rel=0.01)


def test_without_the_door_the_rooms_stay_one_space():
    assert len(rooms([])) == 1


def test_a_car_park_is_read_with_the_cages_in_it():
    big = [slab(0, 0, 1000, 10), slab(0, 790, 1000, 800), slab(0, 0, 10, 800), slab(990, 0, 1000, 800),
           slab(10, 100, 110, 104), slab(106, 10, 110, 40), slab(106, 65, 110, 104)]
    door = {"axis": "angled", "corners_pdf_pts": turned([(106, 40), (110, 40), (110, 65), (106, 65)]), "bounds_pdf_pts": [0, 0, 1, 1]}
    whole = dict(LEFT_OVER, polygon_pdf_pts=turned([(10, 10), (990, 10), (990, 790), (10, 790)]))
    found = rooms_between_painted_walls(dict(OUTLINE, outer_ring_pdf_pts=turned([(0, 0), (1000, 0), (1000, 800), (0, 800)])), [whole], big, [door], [], mm_per_pt=MM)
    m2 = (MM / 1000) ** 2
    assert sorted(r["area_m2"] for r in found) == pytest.approx([96 * 90 * m2, (980 * 780 - 100 * 94) * m2], rel=0.01)


def test_an_outline_proved_another_way_keeps_its_rooms():
    assert [r["region_id"] for r in rooms([DOOR], basis="other")] == ["left"]


def test_a_lift_is_a_crossed_box_at_any_angle():
    box = turned([(0, 0), (60, 0), (60, 60), (0, 60)])
    cross = [{"items": [("l", box[0], box[2]), ("l", box[1], box[3])]}]
    found = crossed_boxes(cross, mm_per_pt=MM)
    assert len(found) == 1 and found[0].area == pytest.approx(3600, rel=0.01)
    assert crossed_boxes([{"items": cross[0]["items"][:1]}], mm_per_pt=MM) == []


def test_the_width_of_a_living_room_and_a_kind_of_flat_are_no_names():
    import re

    assert spelled_out("4M LIVING") == "LIVING"
    words = [(10, 10, 80, 18, "2B+TV/BED", 0, 0, 0), (10, 40, 40, 48, "BED", 0, 1, 0), (44, 40, 50, 48, "2", 0, 1, 1)]
    assert [n[0] for n in printed_room_names(words, re.compile(r"\bBED\b"))] == ["BED 2"]


def test_a_tagged_gap_is_found_on_a_sheet_read_turned():
    """Turned square, an angled wing has no angled wall left in it: a tagged gap there is looked for all the same."""
    import fitz
    from pb_residential_wall_gap_openings import detect_drawn_plan_openings

    page, k = fitz.open().new_page(width=700, height=300), 1000 / 35.28
    # two stubs of wall 6 m apart, one far thinner than the other, so no pair of faces runs through both
    for x0, x1, top in ((20, 20 + 1.5 * k, 100), (20 + 7.5 * k, 20 + 9 * k, 100 + 0.15 * k)):
        for y in (top, 100 + 0.24 * k):
            page.draw_line((x0, y), (x1, y), width=0.96)
        for x in (x0, x1):
            page.draw_line((x, top), (x, 100 + 0.24 * k), width=0.96)
    drawings = page.get_drawings()
    tag = [(120, 125, 140, 133, "RD01", 0, 0, 0)]
    found = {on: [o for o in detect_drawn_plan_openings(drawings, mm_per_pt=35.28, words=tag, tag_words=tag, angled_walls=on, second_look=False)["openings"]
                  if o.get("gap_kind") == "between_wall_ends"] for on in (True, False)}
    assert found[True] == [] and [o["opening_category"] for o in found[False]] == ["garage_door"]
