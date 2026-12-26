"""Rooms whose printed floor level stands below the rest of the house."""
from shapely.geometry import Polygon

from pb_residential_floor_levels import printed_levels, room_floor_drops, walls_down_to_their_floors

MM = 35.2778


def _room(rid, name, x0, y0, x1, y1):
    return {"region_id": rid, "display_name": name, "role": "named_region", "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}


ROOMS = [_room("l", "LIVING", 0, 0, 100, 100), _room("b", "BED 1", 0, 104, 100, 200), _room("g", "GARAGE", 104, 0, 200, 100), _room("y", "LAUNDRY", 104, 104, 200, 200)]
DOORS = [{"opening_category": "door", "bounds_pdf_pts": (20, 100, 45, 104)}, {"opening_category": "door", "bounds_pdf_pts": (120, 100, 145, 104)},
         {"opening_category": "door", "bounds_pdf_pts": (100, 120, 104, 145)}]


def _word(x, y, text):
    return (x, y, x + 30, y + 8, text)


def test_levels_in_metres_or_millimetres_whole_or_in_two_words():
    got = printed_levels([_word(0, 0, "FFL 43.93"), _word(0, 50, "FFL:"), _word(32, 50, "43,360"), _word(0, 90, "RL 12500"), _word(0, 120, "43.93")])
    assert sorted(round(v, 3) for v, _x, _y in got) == [12.5, 43.36, 43.93]


def test_the_garage_is_lower_and_rooms_without_a_level_go_with_the_house():
    words = [_word(40, 40, "FFL 43.93"), _word(140, 40, "FFL 43.36")]
    assert room_floor_drops(ROOMS, DOORS, words, mm_per_pt=MM) == {"g": 0.57}


def test_one_level_two_in_one_room_or_a_storey_apart_say_nothing():
    assert room_floor_drops(ROOMS, DOORS, [_word(40, 40, "FFL 43.93")], mm_per_pt=MM) == {}
    assert room_floor_drops(ROOMS, DOORS, [_word(40, 40, "FFL 43.93"), _word(40, 60, "FFL 43.36")], mm_per_pt=MM) == {}
    assert room_floor_drops(ROOMS, DOORS, [_word(40, 40, "FFL 46.63"), _word(140, 40, "FFL 43.36")], mm_per_pt=MM) == {}


def _wall(pid, a, b, openings=(), role="exterior"):
    return {"proposalId": pid, "start": a, "end": b, "heightM": 2.4, "openings": list(openings), "assembly": {"thicknessMm": 200, "sourceRole": role}}


def test_an_outside_wall_is_parted_where_the_floor_steps_and_a_shared_wall_stays_up():
    house, garage = Polygon([(0.1, 0.1), (5.9, 0.1), (5.9, 5), (0.1, 5)]), Polygon([(6.1, 0.1), (9.9, 0.1), (9.9, 5), (6.1, 5)])
    front = _wall("f", [0.0, 0.0], [10.0, 0.0], [{"offsetM": 1.0, "widthM": 1.5}, {"offsetM": 6.8, "widthM": 2.7}])
    shared = _wall("s", [6.0, 0.0], [6.0, 5.0], role="interior")
    up, down, between = walls_down_to_their_floors([front, shared], [(house, 0.0), (garage, 0.5)])
    assert "floorDropM" not in up and up["heightM"] == 2.4 and len(up["openings"]) == 1
    assert down["floorDropM"] == 0.5 and down["heightM"] == 2.9 and down["end"] == [10.0, 0.0] and down["start"] == up["end"]
    assert abs(down["start"][0] + down["openings"][0]["offsetM"] - 6.8) < 0.002
    assert "floorDropM" not in between and between == shared
