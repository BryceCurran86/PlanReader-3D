"""A garage the outside wall was closed without is taken in where its raised door and side walls are drawn."""
import fitz

from pb_residential_garage_left_out import with_the_garage_left_out

MM = 35.0
PT = 1 / MM


def stroke(*points):
    pts = [fitz.Point(x * PT, y * PT) for x, y in points]
    return {"type": "s", "color": (0, 0, 0), "items": [("l", a, b) for a, b in zip(pts, pts[1:])]}


HOUSE = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[x * PT, y * PT] for x, y in ((0, 0), (9000, 0), (9000, 6000), (0, 6000), (0, 0))], "perimeter_m": 30.0}
SIDES = [stroke((5250, 6000), (5250, 12500)), stroke((5085, 6000), (5085, 12665)), stroke((8750, 6000), (8750, 12500)), stroke((8915, 6000), (8915, 12665))]
DOOR = stroke((5500, 12500), (5500, 10400), (8500, 10400), (8500, 12500))
NAME = [("GARAGE", 7000 * PT, 8500 * PT)]


def test_the_wall_goes_round_the_garage_and_the_garage_is_a_room():
    envelope, rooms = with_the_garage_left_out(HOUSE, [], NAME, [*SIDES, DOOR], mm_per_pt=MM)

    assert [round(r["area_m2"], 1) for r in rooms] == [22.8]
    assert abs(envelope["perimeter_m"] - (30.0 + 2 * 6.665)) < 0.05 and abs(envelope["footprint_area_m2"] - (54.0 + 3.83 * 6.665)) < 0.1


def test_nothing_is_added_without_the_raised_door_or_a_side_wall():
    for drawn in (SIDES, [*SIDES[:2], DOOR]):
        assert with_the_garage_left_out(HOUSE, [], NAME, drawn, mm_per_pt=MM) == (HOUSE, [])


def test_a_garage_already_read_is_left_alone():
    room = {"display_name": "GARAGE", "polygon_pdf_pts": [[x * PT, y * PT] for x, y in ((5250, 6000), (8750, 6000), (8750, 12500), (5250, 12500))]}

    assert with_the_garage_left_out(HOUSE, [room], NAME, [*SIDES, DOOR], mm_per_pt=MM) == (HOUSE, [])
