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
    e = read([*HOUSE, TANK], [*SIZES, word("LAUNDRY", 80, -20)])
    assert e["bbox_m"][1] > 6.0 and e["bbox_m"][0] == pytest.approx(7.0, abs=0.01)


def test_without_an_agreeing_printed_size_it_stays_unresolved():
    e = read(HOUSE, [word("9,300", 100, -80)])
    assert e["status"] == "ABSTAINED" and e["lighter_line_reading"] == "closed_but_no_printed_overall_agrees"
    # whatever weight the inside walls are, it is the printed sizes that prove the outer line
    assert read(HOUSE, [word("9,300", 100, -80)], stroke=0.7)["status"] == "ABSTAINED"
    assert read(HOUSE, stroke=0.7)["status"] == "CANDIDATE"


def test_a_wall_line_already_traced_is_untouched():
    done = {"status": "CANDIDATE", "perimeter_m": 1.0}
    assert envelope_at_sheet_wall_weight(done, HOUSE, SIZES, mm_per_pt=MM, wall_stroke_pt=0.4) == done


def outer(drawings, regions=ROOM, openings=(), words=SIZES):
    from pb_residential_wall_envelope import outer_wall_proved_by_printed_size
    heavy = [dict(d, width=0.7) for d in drawings]
    return outer_wall_proved_by_printed_size(heavy, words, mm_per_pt=MM, openings=openings, regions=regions)


def space(name, x0, y0, x1, y1, role="named_region"):
    return {"role": role, "display_name": name, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def test_a_porch_a_sheet_border_and_a_tank_on_a_pad_are_outside_the_outer_wall():
    porch, pad = box(-60, 20, 0, 90), box(48, -42, 112, 0)
    e = outer([*HOUSE, box(52, -38, 108, -4), pad, porch, box(-300, -300, 500, 500), box(-290, -290, 490, 490)], [*ROOM, space("PORCH", -60, 20, 0, 90)],
              words=[*SIZES, word("LIVING", 250, 300)])      # an area table names the rooms again
    assert e["perimeter_m"] == pytest.approx(24.5, abs=0.02)


def test_an_unnamed_space_against_the_wall_is_a_room_only_when_a_door_opens_into_it():
    side = [*ROOM, space("Unlabelled region 2", 51, -39, 109, -1, role="unclassified_enclosed_region")]
    door = {"opening_category": "door", "axis": "horizontal", "bounds_pdf_pts": [70, 0, 95, T]}
    assert outer([*HOUSE, TANK], side)["bbox_m"][1] == pytest.approx(5.25, abs=0.01)
    assert outer([*HOUSE, TANK], side, [dict(door, opening_category="window")])["bbox_m"][1] == pytest.approx(5.25, abs=0.01)
    assert outer([*HOUSE, TANK], side, [door])["bbox_m"][1] > 6.0


def test_a_meter_box_goes_but_a_real_step_in_the_wall_stays():
    meter = box(60, -8, 80, 0)
    assert outer([*HOUSE, meter])["perimeter_m"] == pytest.approx(24.5, abs=0.02)

    def ring(d):          # the top 60 points of the house step out 8 points (280 mm)
        p = [(d, d), (W + 8 - d, d), (W + 8 - d, 60 - d), (W - d, 60 - d), (W - d, H - d), (d, H - d)]
        return {"type": "s", "color": (0, 0, 0), "width": 0.7, "items": [("l", p[k], p[(k + 1) % 6]) for k in range(6)]}, p

    e = outer([ring(0)[0], ring(T)[0]], [{"role": "named_region", "display_name": "LIVING", "polygon_pdf_pts": ring(T)[1]}], words=[word("7,280", 100, -80)])
    assert e["bbox_m"][0] == pytest.approx(7.28, abs=0.01)


def test_the_traced_wall_is_used_only_when_a_printed_size_agrees():
    assert outer(HOUSE, words=[word("9,300", 100, -80)]) is None
