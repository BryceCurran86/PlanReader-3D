"""A stair of two flights up and back is read with no mark, its landings are floor, and a lift shaft is no floor at all."""
from types import SimpleNamespace as P

import fitz

from pb_residential_room_cells import rooms_by_their_door
from pb_residential_stair_wells import find_stair_wells, floor_without_the_stairs
from pb_residential_shaded_floor_outline import no_floor_names
from pb_residential_takeoff_schedule import unread_floor

MM = 10.0
OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]}


def flight(x, n, going=25.0, wide=110):
    return [{"color": (0, 0, 0), "items": [("l", P(x=x, y=300 + i * going), P(x=x + wide, y=300 + i * going))]} for i in range(n)]


def boxed(x, n, going=28.0, wide=110):
    return [{"color": (0, 0, 0), "items": [("re", fitz.Rect(x, 300 + i * going, x + wide, 300 + (i + 1) * going), 1)]} for i in range(n)]


def test_two_like_flights_with_a_rail_between_them_are_a_stair():
    for drawn, lines in ((flight(100, 8) + flight(220, 8), [8, 8]), (boxed(100, 8) + boxed(225, 8), [9, 9])):
        (well,) = find_stair_wells(drawn, (), (), MM)
        assert well["directions"] == [] and well["tread_lines"] == lines


def test_tiles_boards_and_unlike_flights_are_not():
    assert find_stair_wells(flight(100, 8) + flight(210, 8), (), (), MM) == []                      # they run on without a gap
    assert find_stair_wells(flight(100, 8, 30.0) + flight(220, 8, 30.0), (), (), MM) == []          # 300 mm tiles
    assert find_stair_wells(flight(100, 8) + flight(220, 8, 28.0), (), (), MM) == []                # two goings
    assert find_stair_wells(flight(100, 8) + flight(220, 8, wide=70), (), (), MM) == []             # two widths


def test_the_rest_of_the_space_a_stair_stands_in_is_its_landings():
    space = {"region_id": "r1", "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region 1", "area_m2": 11.5,
             "polygon_pdf_pts": [[100, 150], [330, 150], [330, 650], [100, 650]]}
    wells = find_stair_wells(flight(100, 8) + flight(220, 8), (), (), MM)
    (stair,) = floor_without_the_stairs(rooms_by_their_door([space], (), (), mm_per_pt=MM, outer_wall=OUTER, stairs=wells), wells, MM)
    assert stair["role"] == "named_region" and stair["labels"] == ["STAIR"]
    assert abs(stair["area_m2"] + stair["stair_left_out_m2"] - 11.5) < 0.01 and stair["stair_left_out_m2"] > 3.5
    (left,) = rooms_by_their_door([space], (), (), mm_per_pt=MM, outer_wall=OUTER, stairs=[{**wells[0], "tread_lines": [5]}])
    assert left["role"] == "unclassified_enclosed_region"                                           # part of a stair says nothing of the space


def test_a_lift_shaft_is_not_floor_nobody_read():
    rooms = [{"polygon_pdf_pts": [[0, 0], [1000, 0], [1000, 700], [0, 700]]}, {"polygon_pdf_pts": [[300, 700], [1000, 700], [1000, 1000], [300, 1000]]}]
    (piece,) = unread_floor(OUTER, rooms, MM)
    assert "no_floor" not in piece
    (piece,) = unread_floor({**OUTER, "lift_shafts_pdf_pts": [[[50, 750], [250, 750], [250, 950], [50, 950]]]}, rooms, MM)
    assert piece["no_floor"] == "lift_shaft" and piece["area_m2"] == 9.0
    for word, kind in (("void", "void"), ("LIFT-02", "lift_shaft"), ("LIFTS", None)):
        (piece,) = unread_floor({**OUTER, "no_floor_names_pdf_pts": no_floor_names([(140, 840, 160, 850, word)])}, rooms, MM)
        assert piece.get("no_floor") == kind
