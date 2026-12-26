"""An apartment block's basement: thick retaining walls, service rooms named on two lines, and one large car park."""

import itertools

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import printed_room_names, rooms_between_painted_walls
from pb_residential_wall_envelope import envelope_round_named_dwellings
from pb_residential_wall_gap_openings import walls_as_painted

MM = 70.56                                                                        # 1:200


def fill(x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {"type": "f", "fill": (0.25, 0.25, 0.25), "rect": (x0, y0, x1, y1), "items": [("l", a, b) for a, b in itertools.pairwise(corners)]}


def text(name, x, y, block):
    return (x - 3.0 * len(name), y - 3.0, x + 3.0 * len(name), y + 3.0, name, block, 0, 0)


OUTER = [fill(0, 0, 400, 8), fill(0, 142, 400, 150), fill(0, 0, 8, 150), fill(392, 0, 400, 150)]       # 565 mm thick
INNER = [fill(100, 8, 103, 142), fill(8, 73, 100, 76), fill(50, 8, 53, 73), fill(50, 76, 53, 142)]
WORDS = [text("COMMS", 29, 30, 0), text("ROOM", 29, 37, 1), text("PLANT", 76, 30, 2), text("ROOM", 76, 37, 3), text("BIKE", 23, 100, 4), text("ROOM", 23, 107, 5),
         text("WASTE", 76, 100, 6), text("ROOM", 76, 107, 7), text("CARPARK", 250, 75, 8)]


def test_a_basement_closes_round_its_service_rooms_and_car_park():
    walls = walls_as_painted([*OUTER, *INNER], mm_per_pt=MM)
    line = envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, [], WORDS, mm_per_pt=MM)
    assert line["status"] == "CANDIDATE" and abs(line["perimeter_m"] - 1100 * MM / 1000) < 0.1
    names = printed_room_names(WORDS, _OUTLINED_ROOM_RE)
    rooms = rooms_between_painted_walls(line, [], walls, [], WORDS, mm_per_pt=MM, names=names)
    area = {r["display_name"]: r["area_m2"] for r in rooms}
    assert set(area) == {"COMMS ROOM", "PLANT ROOM", "BIKE ROOM", "WASTE ROOM", "CARPARK"}
    assert abs(area["CARPARK"] - 289 * 134 * (MM / 1000) ** 2) < 1.0


def test_only_a_long_straight_strip_may_be_thicker_than_a_house_wall():
    assert walls_as_painted([fill(0, 0, 30, 8)], mm_per_pt=MM) == [] and walls_as_painted([fill(0, 0, 200, 14)], mm_per_pt=MM) == []
    assert len(walls_as_painted([fill(0, 0, 200, 8)], mm_per_pt=MM)) == 1


def test_a_room_already_named_by_one_word_keeps_it():
    names = printed_room_names([text("LIVING", 50, 50, 0), text("ROOM", 50, 57, 1)], _OUTLINED_ROOM_RE)
    assert [n[0] for n in names] == ["LIVING"]
