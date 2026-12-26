"""Outer wall read from pairs of heavy lines, carried on across openings that are drawn but were not read."""
import fitz
import pytest

from pb_residential_wall_envelope import _ROOM_NAME_RE
from pb_residential_wall_strip_outline import BASIS, envelope_of_wall_strips

MM = 35.277778
M = 1000.0 / MM


def _sheet(*, sill=True, porch=False, note=False, outside_room=False):
    """A 12 x 8 m house of 250 mm walls. Its east wall slopes, and its south wall has a 3 m garage door that nothing read."""
    doc = fitz.open()
    page = doc.new_page(width=900, height=700)
    at = lambda x, y: fitz.Point(150 + x * M, 150 + y * M)
    heavy = lambda *pts: [page.draw_line(at(*a), at(*b), color=(0, 0, 0), width=1.0) for a, b in zip(pts, pts[1:])]
    light = lambda a, b: page.draw_line(at(*a), at(*b), color=(0, 0, 0), width=0.24)
    heavy((4, 8), (0, 8), (0, 0), (12, 0), (14, 8), (7, 8), (7, 7.75), (13.68, 7.75), (11.8, 0.25), (0.25, 0.25), (0.25, 7.75), (4, 7.75), (4, 8))
    heavy((6, 0.25), (6, 6))
    heavy((6.1, 0.25), (6.1, 6))
    if sill:
        light((4, 7.9), (7, 7.9))
    if porch:                                        # a step drawn from the house's corner to a pier, across a porch
        heavy((0, 8), (0, 8.3), (0.25, 8.3), (0.25, 8))
        heavy((0, 11), (0, 11.4), (0.25, 11.4), (0.25, 11), (0, 11))
        heavy((3.75, 8), (3.75, 11.4), (4, 11.4), (4, 8))
        heavy((0.25, 11.15), (3.75, 11.15))
        heavy((0.25, 11.4), (3.75, 11.4))
        light((0.1, 8), (0.1, 11.4))
        page.insert_text(at(1, 10), "PORCH", fontsize=8)
    for x, y, t in ((1, 3, "GARAGE"), (3, 5, "LAUNDRY"), (8, 3, "KITCHEN"), (8, 5, "LIVING"), (9, 6, "BED"), (4, 2, "BATH")):
        page.insert_text(at(x, y), t, fontsize=8)
    page.insert_text(at(1, 14), "SINGLE STOREY", fontsize=8)
    if note:
        page.insert_text(at(1, 15), "Smoke alarms outside each bedroom, kitchen, laundry and garage to comply", fontsize=6)
    if outside_room:
        page.insert_text(at(17, 4), "STUDY", fontsize=8)
    return doc


def _read(doc):
    room = {"role": "named_region", "display_name": "KITCHEN / LIVING", "polygon_pdf_pts": [(150 + x * M, 150 + y * M) for x, y in ((6.2, 0.3), (11.5, 0.3), (13, 7.7), (6.2, 7.7))]}
    return envelope_of_wall_strips({"status": "ABSTAINED"}, doc[0].get_drawings(), (), [room], doc[0].get_text("words"), mm_per_pt=MM)


def test_the_line_closes_across_a_drawn_garage_door_and_along_a_sloping_wall():
    out = _read(_sheet())
    assert out["status"] == "CANDIDATE" and out["basis"] == BASIS
    assert out["perimeter_m"] == pytest.approx(12 + 8 + 14 + 8.246, abs=0.1)
    assert out["footprint_area_m2"] == pytest.approx(104.0, abs=1.0)


def test_a_gap_with_nothing_drawn_in_it_stays_open():
    assert _read(_sheet(sill=False))["status"] == "ABSTAINED"


def test_a_step_drawn_across_a_porch_does_not_take_the_porch_in():
    out = _read(_sheet(porch=True))
    assert out["status"] == "ABSTAINED" or out["footprint_area_m2"] == pytest.approx(104.0, abs=2.5)


def test_room_names_in_a_note_are_not_rooms_but_a_room_outside_holds_the_line():
    assert _read(_sheet(note=True))["status"] == "CANDIDATE"
    held = _read(_sheet(outside_room=True))
    assert held["status"] == "ABSTAINED" and held["wall_strip_reading"] == "a_room_name_is_outside_the_line"


def test_a_storey_is_not_a_store_room():
    assert not _ROOM_NAME_RE.search("STOREY") and _ROOM_NAME_RE.search("STORE") and _ROOM_NAME_RE.search("STOREROOM")
