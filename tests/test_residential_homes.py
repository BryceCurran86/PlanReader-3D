"""Homes side by side on one floor, and the party wall between them."""
from pb_residential_homes import homes_on_this_floor
from pb_residential_takeoff_schedule import build_takeoff_schedule

MM = 35.277778
M = 1000.0 / MM


def _room(name, x0, y0, x1, y1):
    return {"role": "named_region", "display_name": name, "polygon_pdf_pts": [[x0 * M, y0 * M], [x1 * M, y0 * M], [x1 * M, y1 * M], [x0 * M, y1 * M]]}


def _home(at, kitchen="KITCHEN / LIVING"):
    return [_room(kitchen, at, 0, at + 6, 6), _room("BATH", at, 6.1, at + 6, 9)]


def _door(x, y, kind="internal_door"):
    return {"opening_category": kind, "bounds_pdf_pts": [x * M, y * M, (x + 0.8) * M, (y + 0.1) * M]}


DOORS = [_door(2, 6), _door(8.3, 6)]
PAIR = _home(0) + _home(6.25)


def test_two_homes_share_the_wall_their_rooms_face_each_other_across():
    found = homes_on_this_floor(PAIR, DOORS, [], MM)
    assert found["homes"] == 2 and found["home_areas_m2"] == [53.4, 53.4]
    assert 8.8 <= found["party_wall_lm"] <= 9.0


def test_one_house_with_a_door_that_was_not_read_is_not_two_homes():
    assert homes_on_this_floor(_home(0) + [_room("BED 1", 6.25, 0, 12, 6)], DOORS[:1], [], MM) is None
    assert homes_on_this_floor(PAIR, DOORS + [_door(5.9, 3)], [], MM) is None                 # a door through the wall joins them
    assert homes_on_this_floor(PAIR, DOORS, [], None) is None


def test_a_home_named_on_the_plan_needs_no_kitchen_on_an_upper_floor():
    beds = _home(0, "BED 1") + _home(6.25, "BED 1")
    words = [(1 * M, 2 * M, 2 * M, 2.2 * M, "DWELLING", 1, 0, 0), (2 * M, 2 * M, 2.2 * M, 2.2 * M, "A", 1, 0, 1),
             (8 * M, 2 * M, 9 * M, 2.2 * M, "DWELLING", 2, 0, 0), (9 * M, 2 * M, 9.2 * M, 2.2 * M, "B", 2, 0, 1)]
    assert homes_on_this_floor(beds, DOORS, [], MM) is None
    assert homes_on_this_floor(beds, DOORS, words, MM)["homes"] == 2


def test_the_party_wall_is_listed_beside_the_inside_walls_and_not_added_to_them():
    homes = {"homes": 2, "home_areas_m2": [53.4, 53.4], "party_wall_lm": 8.9}
    framing = {"estimated_wall_frame_run_lm": 60.0, "exterior_wall_frame_run_lm": 40.0, "internal_wall_frame_run_lm": 20.0}
    row = next(r for r in build_takeoff_schedule({"homes": homes, "framing": framing})["rows"] if r["key"] == "party_wall")
    assert (row["quantity"], row["status"], row["kind"], row["trades"]) == (8.9, "Estimate", "same", [])
    assert not any(r["key"] == "party_wall" for r in build_takeoff_schedule({})["rows"])
