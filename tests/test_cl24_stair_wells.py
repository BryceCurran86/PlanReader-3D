"""CL24: stairs come from drawn treads with an UP/DN mark; the opening leaves the upper floor area once."""
from types import SimpleNamespace as P

import pytest
from shapely.geometry import box

from pb_residential_ingestion_suite import align_multistorey_levels
from pb_residential_stair_wells import find_stair_wells

MM = 35.277778


def line(x0, y0, x1, y1):
    return {"color": (0, 0, 0), "width": 0.48, "items": [("l", P(x=x0, y=y0), P(x=x1, y=y1))]}


def flight(x0, x1, top, count, going=6.8):
    return [line(x0, top + i * going, x1, top + i * going) for i in range(count)]


# Two flights side by side with a landing above, inside walls at x 552 to 616 and y 327.
U_STAIR = flight(554.2, 583.2, 357.0, 6) + flight(584.2, 613.2, 355.7, 8)
WALLS = [box(549, 327, 552, 405), box(616, 327, 619, 405), box(549, 324, 619, 327)]


def word(text, x=590.0, y=408.0):
    return (x - 4, y - 3, x + 4, y + 3, text, 0, 0, 0)


def turned(drawings):
    return [line(i[1].y, i[1].x, i[2].y, i[2].x) for d in drawings for i in d["items"]]


def test_upper_floor_stair_opening_reaches_the_drawn_walls():
    (well,) = find_stair_wells(U_STAIR, [word("DN")], WALLS, MM)
    assert well["floor_is_open"] and well["tread_lines"] == [8, 6] and well["going_mm"] == 240
    assert well["bbox_pdf_pts"] == [552, 327, 616, pytest.approx(403.3)]
    (side,) = find_stair_wells(turned(U_STAIR), [word("DN", 408.0, 590.0)], [box(b.bounds[1], b.bounds[0], b.bounds[3], b.bounds[2]) for b in WALLS], MM)
    assert side["area_m2"] == well["area_m2"]


def test_ground_floor_stair_keeps_its_floor_and_names_the_space_under_it():
    ground = flight(554.2, 583.2, 357.0, 6) + flight(584.2, 613.2, 355.7, 3)
    store = {"region_id": "r1", "labels": [], "polygon_pdf_pts": [(588, 371), (614, 371), (614, 403), (588, 403)]}
    room = {"region_id": "r2", "labels": ["W.I.P"], "polygon_pdf_pts": [(588, 371), (614, 371), (614, 403), (588, 403)]}
    (well,) = find_stair_wells(ground, [word("UP", 568, 396)], WALLS, MM, [store, room])
    assert not well["floor_is_open"] and well["under_stair_region_ids"] == ["r1"]


@pytest.mark.parametrize("drawings,words", [
    (flight(554.2, 583.2, 357.0, 6, going=2.5), [word("DN")]),    # decking boards
    (flight(554.2, 583.2, 357.0, 6, going=17.0), [word("DN")]),   # joists at 600
    (flight(554.2, 583.2, 357.0, 3), [word("DN")]),               # two steps are not a stair opening
])
def test_other_line_patterns_are_not_stairs(drawings, words):
    assert find_stair_wells(drawings, words, WALLS, MM) == []


@pytest.mark.parametrize("words", [[word("ENTRY")], [word("DN", 900, 900)], [word("UP TO 2400")]])
def test_two_flights_up_and_back_are_a_stair_that_says_no_direction(words):
    (well,) = find_stair_wells(U_STAIR, words, WALLS, MM)         # no mark, another thing's mark, and a note
    assert well["directions"] == [] and not well["floor_is_open"] and well["tread_lines"] == [8, 6]


def level(page, regions, wells=()):
    return {"status": "CANDIDATE", "page_index": page, "mm_per_pt": 1000.0, "regions": regions, "stair_wells": list(wells)}


def room(name, x0, y0, x1, y1):
    return {"region_id": name, "display_name": name, "role": "named_region", "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}


def test_the_opening_is_taken_off_the_upper_floor_once():
    well = {"bbox_pdf_pts": [4, 0, 6, 3], "width_mm": 2000, "going_mm": 240, "floor_is_open": True}
    ground = level(0, [room("LIVING", 0, 0, 10, 5)], [dict(well)])
    covered = align_multistorey_levels([ground, level(1, [room("HALL", 0, 0, 10, 5)], [well])])["levels"]
    assert covered[0]["stair_void_deduction_m2"] == 0 and covered[1]["inter_storey_floor_structure_m2"] == 44
    beside = align_multistorey_levels([ground, level(1, [room("HALL", 0, 0, 4, 5)], [well])])["levels"][1]
    assert beside["inter_storey_floor_structure_m2"] == 20 and beside["stair_opening_m2"] == 6
    named = align_multistorey_levels([ground, level(1, [room("HALL", 0, 0, 4, 5), room("STAIR", 4, 0, 6, 3)], [well])])["levels"][1]
    assert named["inter_storey_floor_structure_m2"] == 20 and named["stair_void_deduction_m2"] == 6


def test_levels_line_up_on_the_stair_they_share():
    stair = {"bbox_pdf_pts": [4, 1, 6, 3], "width_mm": 2250, "going_mm": 240, "floor_is_open": False}
    moved = {**stair, "bbox_pdf_pts": [24, 11, 26, 13], "width_mm": 2213}
    ground = level(0, [room("BATH", 0, 0, 2, 2)], [stair])
    upper = level(1, [room("ENSUITE", 20, 10, 22, 12), room("BED", 15, 5, 19, 9)], [moved])
    aligned = align_multistorey_levels([ground, upper])
    assert aligned["datum_basis"] == "shared_drawn_stair" and aligned["levels"][1]["datum_offset_m"] == [20, 10]
    assert [s["xy_offset_m"] for s in aligned["aligned_wet_plumbing_stacks"]] == [0]
    other = level(1, upper["regions"], [{**moved, "width_mm": 1000}])
    assert align_multistorey_levels([ground, other])["datum_basis"] == "named_room_extents"
