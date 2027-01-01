"""A home's windows are in its outside walls: a gap read as glass between two indoor rooms is something else."""
import pytest
from shapely.geometry import box

from pb_residential_plan_corrections import DRAWN_BY
from pb_residential_windows_inside import is_a_home, windows_between_rooms_settled

MM = 50.0


def _room(name, x0, y0, x1, y1):
    return {"display_name": name, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _gap(**more):
    return {"opening_id": "g1", "opening_category": "window", "bounds_pdf_pts": [140.0, 100.0, 156.4, 102.0], "gap_width_mm": 820.0, "glazing_line_count": 3, **more}


def _word(text, x=145.0, y=92.0):
    return (x, y, x + 8.0, y + 4.0, text)


def _settle(gap, one="BED 1", two="WIR", words=(), outline=box(40, 40, 260, 260)):
    rooms = [_room(one, 100, 50, 200, 100), _room(two, 100, 102, 200, 160)]
    return windows_between_rooms_settled([gap], rooms, words, mm_per_pt=MM, outline=outline)


def test_a_square_set_opening_between_two_rooms_is_a_passage():
    kept, out = _settle(_gap(), words=[_word("820", 130), _word("SQ"), _word("SET", 155)])
    assert [o["opening_category"] for o in kept] == ["open_passage"] and not out


def test_one_leaf_across_a_doorway_between_two_rooms_is_a_sliding_door():
    kept, out = _settle(_gap(glazing_line_count=1), "BEDROOM", "ENSUITE")
    assert [o["opening_category"] for o in kept] == ["sliding_door"] and not out


def test_lines_of_a_wall_or_floor_between_two_rooms_are_no_opening():
    kept, out = _settle(_gap(glazing_line_count=2), "WC", "BATH")
    assert not kept and out[0]["between"] == "WC and BATH"


def test_two_leaves_printed_at_a_cupboard_are_robe_doors():
    gap = _gap(bounds_pdf_pts=[140.0, 100.0, 170.8, 102.0], gap_width_mm=1540.0)
    kept, _out = _settle(gap, "BED 2", "CUPBOARD (no name on plan)", words=[_word("2/770")])
    assert kept[0]["opening_category"] == "robe_slider"


@pytest.mark.parametrize("one,two", [("BED 1", "CUPBOARD (no name on plan)"), ("BED 1", "WINTER COURT"), ("LIVING", "DECK OVER"), ("BED 1", "VOID"),
                                     ("BED 1", "Unlabelled region 4 - review"), ("BED 1", "PATIO")])
def test_a_side_that_may_be_outdoors_leaves_the_window_alone(one, two):
    gap = _gap()
    assert _settle(gap, one, two) == ([gap], [])


@pytest.mark.parametrize("more", [{"label": "W4"}, {"schedule_tag": "W4"}, {"evidence_basis": DRAWN_BY}, {"opening_category": "door"}])
def test_a_numbered_window_or_one_the_estimator_drew_stays(more):
    gap = _gap(**more)
    assert _settle(gap) == ([gap], [])


def test_a_window_on_the_outline_stays_whatever_is_traced_beside_it():
    gap = _gap()
    assert _settle(gap, outline=box(40, 40, 260, 102)) == ([gap], [])


def test_without_an_outline_only_two_different_named_rooms_settle_it():
    gap = _gap()
    assert _settle(gap, "BED 1", "ROOM (no name on plan)", outline=None) == ([gap], [])
    assert _settle(gap, outline=None)[1]


def test_offices_hospitals_and_schools_keep_windows_between_rooms():
    gap = _gap()
    assert _settle(gap, "CLASSROOM 1", "CLASSROOM 2") == ([gap], [])
    assert _settle(gap, "TREATMENT", "WAITING") == ([gap], [])
    assert is_a_home(["OFFICE", "BED 1", "KITCHEN"]) and is_a_home(["GARAGE", "STORE"])
    assert not is_a_home(["OFFICE", "OFFICE 2", "OFFICE 3", "KITCHEN"])


def test_the_glass_beside_a_flats_front_door_onto_the_shared_lobby_stays():
    gap = _gap()
    assert _settle(gap, "LIVING", "LOBBY (no name on plan)") == ([gap], [])
    kept, out = _settle(gap, "LIVING", "LOBBY")         # a room of a house that is only called a lobby is a room like any other
    assert not kept and out


def test_a_door_onto_the_shared_lobby_is_a_front_door_and_its_glass_a_sidelight():
    from pb_residential_opening_takeoff import frames_joined, hardware, note_frames_side_by_side
    shared = {"wall_location": "internal", "adjacent_room_names": ["LIVING", "LOBBY (no name on plan)"]}
    door = {"opening_id": "d", "opening_category": "door", "bounds_pdf_pts": [100.0, 100.0, 117.0, 103.0], "opening_width_mm": 850.0, **shared}
    glass = {"opening_id": "w", "opening_category": "window", "bounds_pdf_pts": [118.0, 100.0, 131.0, 103.0], "opening_width_mm": 650.0, **shared}
    bedroom = {"opening_id": "b", "opening_category": "door", "bounds_pdf_pts": [300.0, 100.0, 316.0, 103.0], "opening_width_mm": 820.0,
               "wall_location": "internal", "adjacent_room_names": ["LIVING", "BEDROOM"]}
    rows = [door, glass, bedroom]
    note_frames_side_by_side(rows, MM)
    assert [o["opening_id"] for o in frames_joined(rows)[0]] == ["w"]
    got = hardware(rows)
    assert (got["entrance_sets"], got["passage_sets"], got["door_seals"]) == (1, 1, 1)
