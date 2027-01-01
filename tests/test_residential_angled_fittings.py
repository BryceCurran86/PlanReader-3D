"""A bathroom at an angle on the sheet is read, measured and placed as a square one is."""
import math

import fitz

from pb_residential_angled_fittings import fittings_at_every_angle, room_angle, turner
from pb_residential_angled_walls import _turned
from pb_residential_drawn_fixtures import drawn_fixtures
from pb_residential_fitted_rooms import fitted_rooms
from pb_vr_ordered_geometry_exporter import _sized_for_editor
from test_residential_drawn_fixtures import MM, house, rect, ring, room, rounded, line, walls

ANGLE = 25.0
DRAWN = [*house(3000, 3000), rect(0, 1000, 550, 2200), rounded(100, 1400, 450, 1800), ring(275, 1600, 25),
         rect(2100, 0, 3000, 900), line((2100, 0), (3000, 900)), line((3000, 0), (2100, 900))]


def _read(drawings, rooms, its_walls, words, square):
    return drawn_fixtures(drawings, rooms, mm_per_pt=MM, walls=its_walls, words=words)


def _at(deg):
    _onto, back = turner(deg)
    bath = room("BATH", 0, 0, 3000, 3000)
    bath = {**bath, "region_id": "r1", "polygon_pdf_pts": [list(back(*p)) for p in bath["polygon_pdf_pts"]]}
    turned = [{**d, "items": [(i[0], *(fitz.Point(*p) for p in i[1:])) for i in d["items"]]} for d in _turned(DRAWN, back)]
    return [bath], fittings_at_every_angle([bath], turned, [(back(*a), back(*b), t) for a, b, t in walls(3000, 3000)], [], MM, _read)


def test_an_angled_bathroom_has_the_same_fittings_and_measures_as_a_square_one():
    square_rooms, square = _at(0.0)
    rooms, found = _at(ANGLE)
    assert abs(room_angle(rooms[0]["polygon_pdf_pts"]) - ANGLE) < 0.1 and room_angle(square_rooms[0]["polygon_pdf_pts"]) == 0.0
    assert sorted(f["kind"] for f in found) == sorted(f["kind"] for f in square) == ["shower", "vanity"]
    assert not any("angle_deg" in f for f in square) and all(abs(f["angle_deg"] - ANGLE) < 0.1 for f in found)
    a, b = fitted_rooms(square, square_rooms, [], MM), fitted_rooms(found, rooms, [], MM)
    for key in ("vanity_lm", "vanities", "showers", "shower_walls_lm", "shower_screens_lm"):
        assert abs(a[key] - b[key]) < 0.02, key


def test_it_stands_in_the_model_at_its_own_angle():
    _rooms, found = _at(ANGLE)
    vanity = next(f for f in found if f["kind"] == "vanity")
    (piece,) = _sized_for_editor({"id": "a", "itemId": vanity["item_id"], "point": [0.0, 0.0, 0.0], "turn": vanity["turn"]}, {**vanity, "width_m": 1.0})
    assert abs(piece["rotationDeg"] - (vanity["turn"] * 90 - ANGLE) % 360) < 0.1
    wide = _sized_for_editor({"id": "a", "itemId": vanity["item_id"], "point": [0.0, 0.0, 0.0], "turn": 0}, {**vanity, "width_m": 4.0})
    if len(wide) > 1:                                                         # the cabinets of one bench stand along its own line
        (x0, _y, z0), (x1, _y1, z1) = wide[0]["point"], wide[-1]["point"]
        assert abs(math.degrees(math.atan2(z1 - z0, x1 - x0)) - ANGLE) < 0.3
