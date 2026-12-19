"""CL10: the outer wall is read at the sheet's own wall line weight, without what stands against it, when printed sizes confirm it."""
import pytest

from pb_residential_wall_envelope import envelope_at_sheet_wall_weight, trace_exterior_wall_envelope

MM = 35.0
W, H, T = 200.0, 150.0, 7.0          # 7,000 x 5,250 mm, walls 245 mm


def box(x0, y0, x1, y1, w=0.4):
    c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return {"type": "s", "color": (0, 0, 0), "width": w, "items": [("l", c[k], c[(k + 1) % 4]) for k in range(4)]}


HOUSE = [box(0, 0, W, H), box(T, T, W - T, H - T)]
TANK = box(50, -40, 110, 0)                 # 2,100 x 1,400 mm against the wall
PIPE = box(150, -15, 155, 0)                # 175 mm wide
ROOM = [{"role": "named_region", "display_name": "LIVING", "polygon_pdf_pts": [[T, T], [W - T, T], [W - T, H - T], [T, H - T]]}]


def word(text, x, y, tall=False):
    return (x - 4, y - 10, x + 4, y + 10, text) if tall else (x - 10, y - 4, x + 10, y + 4, text)


SIZES = [word("7,000", 100, -80), word("5,250", -60, 75, tall=True)]


def read(drawings, words=SIZES, stroke=0.4):
    first = trace_exterior_wall_envelope(drawings, mm_per_pt=MM, regions=ROOM)
    assert first["status"] == "ABSTAINED"
    return envelope_at_sheet_wall_weight(first, drawings, words, mm_per_pt=MM, wall_stroke_pt=stroke, regions=ROOM)


def test_tank_and_downpipe_are_not_part_of_the_wall_line():
    e = read([*HOUSE, TANK, PIPE])
    assert e["status"] == "CANDIDATE" and e["bbox_m"] == pytest.approx([7.0, 5.25], abs=0.01)
    assert e["perimeter_m"] == pytest.approx(24.5, abs=0.02)


def test_a_space_with_a_room_name_is_kept():
    e = read([*HOUSE, TANK], [*SIZES, word("PORCH", 80, -20)])
    assert e["bbox_m"][1] > 6.0 and e["bbox_m"][0] == pytest.approx(7.0, abs=0.01)


def test_without_an_agreeing_printed_size_it_stays_unresolved():
    e = read(HOUSE, [word("9,300", 100, -80)])
    assert e["status"] == "ABSTAINED" and e["lighter_line_reading"] == "closed_but_no_printed_overall_agrees"
    assert read(HOUSE, stroke=0.7)["status"] == "ABSTAINED"


def test_a_wall_line_already_traced_is_untouched():
    done = {"status": "CANDIDATE", "perimeter_m": 1.0}
    assert envelope_at_sheet_wall_weight(done, HOUSE, SIZES, mm_per_pt=MM, wall_stroke_pt=0.4) == done
