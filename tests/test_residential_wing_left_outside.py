"""An outline that runs behind a wing of the house, told by rooms named outside it and nowhere inside."""
from pb_residential_wall_envelope import ROOMS_THAT_SHOW_A_WING, named_rooms_just_outside, rooms_only_outside

MM = 35.277778
OUTLINE = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [300, 0], [300, 200], [0, 200]]}
INSIDE = [("BED 02", 50, 50), ("L'DRY", 150, 50), ("BATH", 250, 50)]


def only(names):
    return rooms_only_outside(named_rooms_just_outside(OUTLINE, names, mm_per_pt=MM), names, (), OUTLINE, mm_per_pt=MM)


def test_a_wing_with_its_own_rooms_is_noticed():
    found = only([*INSIDE, ("ENTRY", 100, 240), ("RUMPUS", 200, 260)])
    assert sorted(found) == ["ENTRY", "RUMPUS"] and len(found) >= ROOMS_THAT_SHOW_A_WING


def test_room_names_along_the_dimension_lines_are_not_a_wing():
    assert only([*INSIDE, ("BED 02", 50, 240), ("LAUNDRY", 150, 240), ("BATH", 250, 240)]) == []


def test_two_rooms_on_one_dimension_line_are_not_counted_again():
    assert only([*INSIDE, ("ENTRY", 100, 240), ("ENTRY - LAUNDRY", 200, 240)]) == ["ENTRY"]
