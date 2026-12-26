"""A carport, court or porch with an open side is measured to the edge drawn there, never to a paving line, and never taken for house."""
from shapely.geometry import box

from pb_residential_materials_measurements import (
    compute_independent_residential_measurements,
)
from pb_residential_outdoor_edges import (
    outdoors_closed_by_drawn_edges,
    with_outdoors_closed_by_drawn_edges,
)
from pb_residential_storey_footprints import storey_footprint

MM = 35.2778                      # 1:100, so a metre is 28.35 points
HOUSE = box(100, 100, 400, 300)


def _line(x0, y0, x1, y1):
    return {"items": [("l", (x0, y0), (x1, y1))], "rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), "type": "s", "color": (0, 0, 0), "width": 0.5}


def _dashed(x0, y0, x1, y1, n=20):
    return [_line(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, x0 + (x1 - x0) * (i + 0.7) / n, y0 + (y1 - y0) * (i + 0.7) / n) for i in range(n)]


def _porch(extra=()):
    return [_line(200, 300, 200, 360), _line(320, 300, 320, 360), _line(200, 360, 320, 360), *extra]


def _areas(drawings, names=(("PORCH", 260, 330),), printed=None):
    return [(n, round(p.area * (MM / 1000) ** 2, 1)) for n, p in
            outdoors_closed_by_drawn_edges(list(names), drawings, HOUSE, [], mm_per_pt=MM, printed_m2=printed or {})]


def test_solid_and_dashed_edges_close_it():
    assert _areas(_porch()) == [("PORCH", 9.0)]
    assert _areas([*_dashed(200, 300, 200, 360), *_dashed(320, 300, 320, 360), *_dashed(200, 360, 320, 360)]) == [("PORCH", 9.0)]


def test_deck_boards_and_paving_do_not_cut_it_up():
    boards = [_line(200, 300 + 4 * i, 320, 300 + 4 * i) for i in range(15)]
    assert _areas(_porch(boards)) == [("PORCH", 9.0)]


def test_an_open_side_with_nothing_drawn_stays_unmeasured():
    assert _areas([_line(200, 300, 200, 360), _line(320, 300, 320, 360)]) == []


def test_two_names_in_one_space_are_not_guessed_apart():
    assert _areas(_porch(), names=(("PORCH", 230, 330), ("DECK", 290, 330))) == []


def test_a_printed_area_is_left_to_stand():
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [list(p) for p in HOUSE.exterior.coords]}
    room = {"region_id": "r1", "display_name": "LIVING", "role": "named_region", "area_m2": 70.0, "polygon_pdf_pts": [list(p) for p in box(104, 104, 396, 296).exterior.coords]}
    names = [("PORCH", 260, 330), ("LIVING", 200, 200)]
    assert len(with_outdoors_closed_by_drawn_edges([room], names, _porch(), wall, mm_per_pt=MM, printed_m2={"PORCH": 9.4})) == 1
    both = with_outdoors_closed_by_drawn_edges([room], names, _porch(), wall, mm_per_pt=MM)
    assert [r["display_name"] for r in both] == ["LIVING", "PORCH"]
    # open at the side: no part of the house outline, and no ceiling of its own
    assert storey_footprint(wall, both, MM).equals(storey_footprint(wall, [room], MM))
    m = compute_independent_residential_measurements(both, [], mm_per_pt=MM, wall_height_mm=2700.0)
    porch = next(c for c in m["ceiling_measurements"] if c["display_name"] == "PORCH")
    assert not porch["measured_ceiling_area_m2"]


def test_the_last_word_says_a_space_is_outdoors():
    from pb_residential_room_geometry import _classify_space

    assert {_classify_space(n, "") for n in ("LIVING COURT", "DINING TERRACE", "MASTER BALCONY", "COURT 2", "CARPORT")} == {"outdoor_covered"}
    assert _classify_space("LIVING / DECK", "") == "living_open_plan" and _classify_space("GARDEN BEDROOM", "") == "bedroom"
