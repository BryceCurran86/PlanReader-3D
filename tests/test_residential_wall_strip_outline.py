"""Outer wall read from pairs of heavy lines, carried on across openings that are drawn but were not read."""
import itertools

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
    heavy = lambda *pts: [page.draw_line(at(*a), at(*b), color=(0, 0, 0), width=1.0) for a, b in itertools.pairwise(pts)]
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


def _read(doc, room=((6.2, 0.3), (11.5, 0.3), (13, 7.7), (6.2, 7.7))):
    room = {"role": "named_region", "display_name": "KITCHEN / LIVING", "polygon_pdf_pts": [(150 + x * M, 150 + y * M) for x, y in room]}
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


def test_lettering_that_is_no_text_uses_the_names_read_in_the_rooms():
    doc = _sheet()
    rooms = [{"role": "named_region", "display_name": n, "labels": [n], "polygon_pdf_pts": [(150 + x * M, 150 + y * M) for x, y in q]} for n, q in (
        ("KITCHEN", ((6.2, 0.3), (11.5, 0.3), (12, 4), (6.2, 4))), ("LIVING", ((6.2, 4), (12, 4), (13, 7.7), (6.2, 7.7))), ("GARAGE", ((0.3, 0.3), (5.9, 0.3), (5.9, 7.7), (0.3, 7.7))))]
    read = lambda rs: envelope_of_wall_strips({"status": "ABSTAINED"}, doc[0].get_drawings(), (), rs, (), mm_per_pt=MM)
    assert read(rooms)["status"] == "CANDIDATE" and read(rooms)["footprint_area_m2"] == pytest.approx(104.0, abs=1.0)
    assert read(rooms[:1])["status"] == "ABSTAINED"


def _altered(*, glass=True, office=False, dimension=False):
    """An old 8 x 8 m house in solid grey, and a new 4 x 8 m room beside it drawn in outline, joined on one side only by glass between two corners."""
    doc = fitz.open()
    page = doc.new_page(width=900, height=700)
    at = lambda x, y: fitz.Point(150 + x * M, 150 + y * M)
    for x0, y0, x1, y1 in ((0, 0, 8, .25), (0, 7.75, 8, 8), (0, 0, .25, 8), (7.75, 0, 8, 8), (4, 0, 4.1, 8)):
        page.draw_rect(fitz.Rect(at(x0, y0), at(x1, y1)), color=None, fill=(.5, .5, .5))
    heavy = lambda *pts: [page.draw_line(at(*a), at(*b), color=(0, 0, 0), width=1.0) for a, b in itertools.pairwise(pts)]
    heavy((8, 0), (12, 0), (12, 8), (11.75, 8), (11.75, .25), (8, .25))
    heavy((10.5, .25), (10.5, 6))
    heavy((10.6, .25), (10.6, 6))
    if glass:
        for y in (7.8, 7.9):
            page.draw_line(at(8, y), at(11.75, y), color=(0, 0, 0), width=.24)
    for x, y, t in ((1, 3, "GARAGE"), (1, 5, "LAUNDRY"), (5, 3, "KITCHEN"), (5, 5, "LIVING"), (9, 4, "BED")):
        page.insert_text(at(x, y), t, fontsize=8)
    if office:
        page.insert_text(at(14, 4), "OFFICE", fontsize=8)
    if dimension:
        page.insert_text(at(1, 10), "GARAGE", fontsize=6)
        page.insert_text(at(1, 9.7), "4000", fontsize=6)
    return _read(doc, ((4.2, .3), (7.7, .3), (7.7, 7.7), (4.2, 7.7)))


def test_solid_old_walls_and_new_ones_in_outline_close_together_with_the_glass_between_them():
    out = _altered()
    assert out["status"] == "CANDIDATE" and out["footprint_area_m2"] == pytest.approx(96.0, abs=1.5)
    assert _altered(glass=False)["status"] == "ABSTAINED"


def test_an_office_beside_the_line_holds_it_and_a_name_in_a_row_of_sizes_does_not():
    assert _altered(office=True)["status"] == "ABSTAINED"
    assert _altered(dimension=True)["status"] == "CANDIDATE"


def _with_a_court(walled):
    """A courtyard inside the house. When it is not walled in, its space runs through to the outside."""
    doc = _sheet()
    page = doc[0]
    page.insert_text(fitz.Point(150 + 9 * M, 150 + 1.2 * M), "COURTYARD", fontsize=6)
    spot = ((8.5, 0.6), (10.5, 0.6), (10.5, 2), (8.5, 2)) if walled else ((8.5, -3), (10.5, -3), (10.5, 2), (8.5, 2))
    poly = lambda q: [(150 + x * M, 150 + y * M) for x, y in q]
    rooms = [{"role": "named_region", "display_name": "KITCHEN / LIVING", "polygon_pdf_pts": poly(((6.2, 2.2), (12, 2.2), (13, 7.7), (6.2, 7.7)))},
             {"role": "named_region", "display_name": "COURTYARD", "polygon_pdf_pts": poly(spot)}]
    return envelope_of_wall_strips({"status": "ABSTAINED"}, page.get_drawings(), (), rooms, page.get_text("words"), mm_per_pt=MM)


def test_a_court_walled_in_on_every_side_does_not_hold_the_line_and_an_open_one_does():
    assert _with_a_court(True)["status"] == "CANDIDATE"
    held = _with_a_court(False)
    assert held["status"] == "ABSTAINED" and held["wall_strip_reading"] == "a_porch_or_balcony_is_inside_the_line"
