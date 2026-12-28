"""Finishes printed as codes that the sheet's own key explains, and an open room with two of them."""
import pytest
from shapely.geometry import Polygon

from pb_residential_finish_codes import finish_shares, finishes_by_code, key_of_finish_codes, words_with_codes_spelled
from pb_residential_takeoff_schedule import build_takeoff_schedule

MM = 35.277778
M = 1000.0 / MM


def _w(x, y, text, block, n=0):
    return (x, y, x + 5.0 * len(text), y + 7, text, block, 0, n)


KEY = [_w(20, 40, "[T]", 1), _w(45, 40, "TILES", 2), _w(18, 56, "[TF]", 3), _w(45, 56, "TIMBER", 4), _w(80, 56, "FLOORING", 4, 1), _w(20, 72, "[C]", 5), _w(45, 72, "CARPET", 6)]
PLAN = [_w(300, 200, "KITCHEN", 7), _w(310, 212, "[T]", 8), _w(300, 300, "LOUNGE", 9), _w(308, 312, "[TF]", 10), _w(400, 300, "[X]", 11)]


def test_only_codes_the_key_explains_are_read_and_the_key_itself_is_no_room():
    assert {c: f for c, (f, _at) in key_of_finish_codes(KEY + PLAN).items()} == {"[T]": "TILES", "[TF]": "TIMBER", "[C]": "CARPET"}
    assert [f for f, _x, _y in finishes_by_code(KEY + PLAN)] == ["TILES", "TIMBER"]
    assert [w[4] for w in words_with_codes_spelled(KEY + PLAN)][-5:] == ["KITCHEN", "TILES", "LOUNGE", "TIMBER", "[X]"]
    assert finishes_by_code(PLAN) == [] and words_with_codes_spelled(PLAN) == PLAN


def test_a_finish_beside_one_code_alone_or_a_code_with_two_meanings_is_no_key():
    assert key_of_finish_codes(KEY[:2] + PLAN) == {}
    assert "[T]" not in key_of_finish_codes([*KEY, _w(20, 88, "[T]", 12), _w(45, 88, "TIMBER", 13)])


# a 4 x 3 m kitchen opening off a 10 x 5 m lounge
ROOM = Polygon([(x * M, y * M) for x, y in ((3, 0), (7, 0), (7, 3), (10, 3), (10, 8), (0, 8), (0, 3), (3, 3))])
SPOTS = [("TILES", 5 * M, 1 * M), ("TIMBER", 5 * M, 6 * M)]


def _dashes(y=3.0, upto=7.0):
    return [{"color": (0, 0, 0), "items": [("l", (x / 10 * M, y * M), ((x + 3) / 10 * M, y * M))]} for x in range(30, int(upto * 10), 6)]


def test_the_change_is_the_line_drawn_across_the_mouth_between_two_wall_ends():
    shares = finish_shares(ROOM, SPOTS, _dashes(), MM)
    assert shares == pytest.approx({"TILES": 12 / 62, "TIMBER": 50 / 62}, abs=0.005)


def test_nothing_is_split_where_no_line_is_drawn_or_one_finish_is_printed():
    assert finish_shares(ROOM, SPOTS, [], MM) is None
    assert finish_shares(ROOM, SPOTS, _dashes(upto=4.5), MM) is None
    assert finish_shares(ROOM, SPOTS, _dashes(y=2.0), MM) is None
    assert finish_shares(ROOM, [SPOTS[0], ("TILES", 5 * M, 6 * M)], _dashes(), MM) is None


def test_a_mix_the_plan_does_not_part_waits_for_review_under_no_trade():
    row = {"region_id": "1", "display_name": "LOUNGE / KITCHEN", "finished_installation_area_m2": 62.0}
    rows = {r["key"]: r for r in build_takeoff_schedule({"measurements": {"floor_measurements": [row], "floor_totals_by_finish_m2": {"mixed:tiles+timber": 62.0}}})["rows"]}
    mixed = rows["floor.mixed:tiles+timber"]
    assert (mixed["status"], mixed["trades"], mixed["item"]) == ("Needs review", [], "Tiles and timber in one open room")
    row["finish_shares"] = {"tiles": 0.2, "timber": 0.8}
    rows = {r["key"]: r for r in build_takeoff_schedule({"measurements": {"floor_measurements": [row], "floor_totals_by_finish_m2": {"tiles": 12.4, "timber": 49.6}}})["rows"]}
    assert rows["floor.tiles"]["status"] == "Estimate" and rows["floor.timber"]["quantity"] == 49.6
