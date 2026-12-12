"""Colour or nearby ink alone never withdraws a proven opening.

Positive-ownership negatives (MAX 21:20, item 5). A grey or black box drawn in a wall gap is not, by its colour or
its presence, evidence that equipment owns the gap. A real black door beside green site hatch is not an opening drawn
in owner-excluded green ink. Only the opening's OWN members drawn in green withdraw it (the positive control). Every
case runs in two drafting styles, each upright and on its side. Synthetic drawings only.
"""
from __future__ import annotations

import fitz
import pytest

import pb_physical_opening_authority as opening
from pb_migration_contracts import EvidenceResolutionStatus as Status
from test_micro_gap_opening_evidence_negatives import _discovered, _prove

THICKNESS, GAP, LEFT = 20.0, 40.0, 120.0
BLACK, GREY, GREEN = (0.0, 0.0, 0.0), (0.5, 0.5, 0.5), (0.0, 0.6, 0.0)


def _pdf(*, vertical, filled, wall_colour=BLACK, extra=()):
    def p(along, across):
        return fitz.Point(across + 100.0, along) if vertical else fitz.Point(along, across + 80.0)

    right = LEFT + GAP
    document = fitz.open()
    page = document.new_page(width=520.0, height=520.0)
    shape = page.new_shape()
    if filled:
        for a, b in ((20.0, LEFT), (right, right + 100.0)):
            shape.draw_polyline([p(a, 0.0), p(b, 0.0), p(b, THICKNESS), p(a, THICKNESS), p(a, 0.0)])
        shape.finish(width=2.0, color=wall_colour, fill=(0.6, 0.6, 0.6), closePath=True)
    else:
        for start, end in (((20.0, 0.0), (LEFT, 0.0)), ((right, 0.0), (right + 100.0, 0.0)),
                           ((20.0, THICKNESS), (LEFT, THICKNESS)), ((right, THICKNESS), (right + 100.0, THICKNESS)),
                           ((LEFT, 0.0), (LEFT, THICKNESS)), ((right, 0.0), (right, THICKNESS))):
            shape.draw_line(p(*start), p(*end))
        shape.finish(width=1.0, color=wall_colour)
    for kind, args, style in extra:
        if kind == "box":
            a0, c0, a1, c1 = args
            shape.draw_polyline([p(LEFT + a0, c0), p(LEFT + a1, c0), p(LEFT + a1, c1), p(LEFT + a0, c1),
                                 p(LEFT + a0, c0)])
        else:
            (a0, c0), (a1, c1) = args
            shape.draw_line(p(LEFT + a0, c0), p(LEFT + a1, c1))
        shape.finish(**style)
    shape.commit()
    data = document.tobytes()
    document.close()
    return data


STYLES = [(v, f) for v in (False, True) for f in (False, True)]
STYLE_IDS = ["stroked_on_side", "filled_on_side", "stroked_upright", "filled_upright"]


def _proven(data):
    _authority, results = _prove(data)
    found = _discovered(results)
    return found, [r for r in found if r.status is Status.CORROBORATED]


@pytest.mark.parametrize("vertical,filled", STYLES, ids=STYLE_IDS)
@pytest.mark.parametrize("box", [
    dict(width=0.5, color=GREY, fill=(0.8, 0.8, 0.8), closePath=True),
    dict(width=0.5, color=BLACK, closePath=True),
], ids=["grey_filled_box", "black_outlined_box"])
def test_a_box_in_the_gap_is_not_equipment_ownership_by_colour_or_presence(vertical, filled, box):
    # A unit standing in the gap and reaching into the room; nothing on the source says it owns the gap.
    found, proven = _proven(_pdf(vertical=vertical, filled=filled,
                                 extra=[("box", (2.0, -25.0, GAP - 2.0, THICKNESS - 2.0), box)]))
    clear_found, clear_proven = _proven(_pdf(vertical=vertical, filled=filled))
    assert clear_proven and proven
    assert {r.candidate.structural_pattern for r in proven} == {r.candidate.structural_pattern for r in clear_proven}
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in found)


@pytest.mark.parametrize("vertical,filled", STYLES, ids=STYLE_IDS)
def test_a_black_door_beside_green_site_hatch_stays_proven(vertical, filled):
    hatch = [("line", ((-60.0 + 8.0 * i, THICKNESS + 2.0), (-50.0 + 8.0 * i, THICKNESS + 30.0)),
              dict(width=0.3, color=GREEN)) for i in range(30)]
    found, proven = _proven(_pdf(vertical=vertical, filled=filled, extra=hatch))
    assert proven
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in found)


@pytest.mark.parametrize("vertical", [False, True], ids=["on_side", "upright"])
def test_positive_control_an_opening_drawn_entirely_in_green_is_withdrawn(vertical):
    found, proven = _proven(_pdf(vertical=vertical, filled=False, wall_colour=GREEN))
    assert found and not proven
    assert all(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in found)
