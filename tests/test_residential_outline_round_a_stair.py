"""The walls of a stair are not the outside wall of the building it stands in."""
from pb_residential_wall_envelope import not_round_a_stair_alone


def _box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def _room(name, *box):
    return {"display_name": name, "polygon_pdf_pts": _box(*box)}


OUTLINE = {"status": "CANDIDATE", "outer_ring_pdf_pts": _box(0, 0, 50, 20), "footprint_area_m2": 5.0, "perimeter_m": 11.0}
STAIR = _room("STAIR", 2, 2, 48, 18)


def test_an_outline_round_a_stair_alone_is_held():
    got = not_round_a_stair_alone(OUTLINE, [STAIR, _room("GARAGE", 100, 100, 200, 200)])
    assert (got["status"], got["reason"]) == ("ABSTAINED", "goes_round_a_stair_alone") and "footprint_area_m2" not in got


def test_any_other_outline_stays():
    assert not_round_a_stair_alone(OUTLINE, [_room("STAIR", 2, 2, 24, 18), _room("STORE", 26, 2, 48, 18)]) == OUTLINE
    assert not_round_a_stair_alone(OUTLINE, []) == OUTLINE
    wide = dict(OUTLINE, outer_ring_pdf_pts=_box(0, 0, 400, 400))      # a whole floor where only the stair was read
    assert not_round_a_stair_alone(wide, [STAIR]) == wide
