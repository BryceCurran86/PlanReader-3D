"""The heading of a boxed note names no room, though a room's word stands in it."""
import re

from pb_residential_room_cells import printed_room_names

ROOMS = re.compile(r"\b(?:STAIR|KITCHEN|BATH)\b", re.IGNORECASE)


def word(x, y, text):
    return (x, y, x + 6 * len(text), y + 8, text, 0, y, x)


def test_note_headings_are_left_out():
    words = [word(10, 10, "Stair"), word(42, 10, "Specification"), word(10, 60, "KITCHEN"), word(54, 60, "DETAILS"), word(10, 120, "BATH")]
    assert [n[0] for n in printed_room_names(words, ROOMS)] == ["BATH"]


def test_an_indoor_box_off_by_itself_is_no_room():
    from pb_residential_room_cells import standing_clear_of_the_house

    def room(name, x):
        return {"display_name": name, "polygon_pdf_pts": [[x, 0], [x + 50, 0], [x + 50, 50], [x, 50]]}

    house = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [100, 0], [100, 100], [0, 100]]}
    clear = [r["display_name"] for r in (room("BATH", 20), room("L'DRY", 103), room("ENTRY", 200), room("PORCH", 200))
             if standing_clear_of_the_house(r, house, mm_per_pt=35.28)]
    assert clear == ["ENTRY"]
    assert not standing_clear_of_the_house(room("ENTRY", 200), {"status": "ABSTAINED"}, mm_per_pt=35.28)
