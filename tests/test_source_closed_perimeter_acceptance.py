"""A closed perimeter with stray ink outside it: accepted only when the sheet shows nothing else is a building. Synthetic only."""
from __future__ import annotations

import math
from types import SimpleNamespace

import fitz
import pytest
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

import pb_new_exterior_wall_preflight  # noqa: F401  (import order: the preflight module loads first)
import pb_source_closed_perimeter_acceptance as rule

RING = box(0, 0, 400, 300).difference(box(8, 8, 392, 292))
BAND = 8.0


def word(text, x, y, block, height=12.0, line=0):
    return (x, y, x + 7.0 * len(text), y + height, text, block, line, 0)


NAMES = (word("OFFICE", 40, 60, 1), word("LAUNDRY", 200, 60, 2), word("STORE", 40, 200, 3))
MARKS = (box(500, 0, 508, 300), box(-120, 400, 300, 407), box(440, 100, 446, 112))   # table edge, sheet border, marker


def decide(marks=MARKS, words=NAMES, ring=RING, identity=lambda bar: False):
    return rule.outside_ink_is_detached_and_unnamed(
        ring, [SimpleNamespace(polygon=m) for m in marks], BAND, words, identity)


def test_loose_marks_outside_a_perimeter_that_holds_every_room_name_are_accepted():
    assert decide() == (True, rule.ACCEPTED)
    notes = NAMES + (word("GENERAL", 520, 20, 9), word("NOTES", 580, 20, 9), word("REFUSE", 450, 200, 10), word("PORCH", -80, 60, 11))
    assert decide(words=notes)[0]
    sentence = tuple(word(t, 520 + 60 * i, 60, 12) for i, t in enumerate("ALL TOILET AND LAUNDRY WALLS".split()))
    assert decide(words=NAMES + sentence)[0]
    small = (word("LAUNDRY", 520, 90, 13, height=6.0),)
    assert decide(words=NAMES + small)[0]


@pytest.mark.parametrize("extra, reason", [
    ((word("GARAGE", 520, 60, 9),), "room_name_outside_the_perimeter"),
    ((word("BED", 520, 60, 9), word("2", 545, 60, 9)), "room_name_outside_the_perimeter"),
    ((word("WORKSHOP", 520, 60, 9, height=20.0),), "room_name_outside_the_perimeter"),
    ((word("SECTION", 100, 340, 9), word("4", 160, 340, 9)), "section_or_elevation_title_on_the_sheet"),
])
def test_a_name_that_tells_of_another_building_or_view_abstains(extra, reason):
    assert decide(words=NAMES + extra) == (False, reason)


def test_too_little_naming_abstains():
    assert decide(words=NAMES[:1])[1] == "fewer_than_two_room_names_inside"
    assert decide(words=(NAMES[0], word("OFFICE", 200, 60, 2)))[1] == "fewer_than_two_room_names_inside"
    assert decide(words=())[1] == "fewer_than_two_room_names_inside"
    unblocked = tuple({"text": w[4], "bbox_pdf_pts": w[:4]} for w in NAMES)
    assert decide(words=unblocked)[1] == "fewer_than_two_room_names_inside"


@pytest.mark.parametrize("marks, reason", [
    ((box(400, 100, 480, 108),), "outside_ink_attached_to_the_perimeter"),                        # a wing wall touching the building
    ((box(405, 100, 480, 108),), "outside_ink_attached_to_the_perimeter"),                        # stopping short by less than a wall
    ((box(430, 0, 438, 300), box(430, 292, 600, 300)), "outside_ink_a_doorway_from_the_perimeter"),
    ((box(500, 0, 600, 8), box(500, 92, 600, 100), box(592, 0, 600, 100)), "outside_ink_holds_a_space"),   # open-fronted shed
    ((box(500, 0, 600, 8), box(500, 92, 600, 100), box(592, 0, 600, 100), box(500, 0, 508, 100)), "outside_ink_holds_a_space"),
    ((box(500, 0, 600, 8), box(500, 92, 600, 100), box(592, 14, 600, 86)), "outside_ink_holds_a_space"),   # the same, corners not joined
])
def test_ink_that_may_be_part_of_a_building_abstains(marks, reason):
    assert decide(marks) == (False, reason)


def test_wall_identity_abstains():
    assert decide(identity=lambda bar: bar.polygon.equals(MARKS[2])) == (False, "outside_ink_has_wall_identity")


def test_decision_ignores_order_pieces_position_turn_and_scale():
    shed = (box(500, 0, 600, 8), box(500, 92, 600, 100), box(592, 0, 600, 100))
    split = (box(500, 0, 508, 140), box(500, 140, 508, 300), *MARKS[1:])
    assert decide(split) == decide(split[::-1]) == decide(words=NAMES[::-1]) == (True, rule.ACCEPTED)
    for scale, dx, dy in ((1.0, 37.5, -12.25), (2.5, 0, 0), (0.6, 900, 40)):
        for turn in (0, 90, 180):
            def move(shape):
                return affinity.translate(affinity.rotate(affinity.scale(shape, scale, scale, origin=(0, 0)), turn, origin=(0, 0)), dx, dy)
            words = tuple((*move(box(*w[:4])).bounds, *w[4:]) for w in NAMES)
            for marks, expected in ((MARKS, True), (shed, False)):
                got = rule.outside_ink_is_detached_and_unnamed(
                    move(RING), [SimpleNamespace(polygon=move(m)) for m in marks], BAND * scale, words, lambda bar: False)
                assert got[0] is expected


def test_nothing_is_changed_or_authorised():
    words, before = list(NAMES), repr(NAMES)
    decide(words=words)
    assert repr(tuple(words)) == before
    assert isinstance(unary_union([RING]), Polygon) and math.isclose(RING.area, 400 * 300 - 384 * 284)


# ---------------------------------------------------------------- through the real exterior step
T = 9.0


def _wall(rect):
    shape = fitz.Rect(*rect)
    return {"items": [("re", shape, 1)], "rect": shape, "fill": (0.0, 0.0, 0.0), "color": None, "width": None, "layer": "Enclosure_WallExternal", "type": "f"}


def _mark(rect):
    return {**_wall(rect), "layer": ""}


def _attempt(extra=(), words=()):
    house = [_wall(r) for r in ((100, 100, 700, 100 + T), (100, 600 - T, 700, 600), (100, 100, 100 + T, 600), (700 - T, 100, 700, 600),
                                (395, 100, 395 + T, 600))]
    return pb_new_exterior_wall_preflight.attempt_source_native_outer_wall_first([*house, *extra], source_words=words)


def test_the_exterior_step_reports_the_accepted_ink_and_grants_nothing():
    words = (word("OFFICE", 200, 200, 1), word("LAUNDRY", 500, 200, 2))
    clean = _attempt(words=words)
    assert clean.status == "CANDIDATE" and clean.reason == "source_closed_painted_wall_ring_needs_exterior_role_authentication"
    strip = _mark((860, 100, 869, 600))
    found = _attempt([strip], words)
    assert found.status == "CANDIDATE" and found.reason == rule.ACCEPTED == found.outside_ink_acceptance_reason
    assert found.polygon_pdf_pts == clean.polygon_pdf_pts
    assert found.diagnostic_wall_bands_outside_loop >= 1 and found.diagnostic_outside_source_path_sample
    assert not (found.physical_wall_authenticated or found.internal_wall_filter_authorized or found.measurement_authorized)
    for extra, text in (([strip], words[:1]), ([_wall((860, 100, 869, 600))], words), ([strip], (*words, word("GARAGE", 900, 300, 3)))):
        assert _attempt(extra, text).status == "ABSTAINED"
