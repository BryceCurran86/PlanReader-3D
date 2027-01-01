"""Beams drawn in broken lines and furniture standing in a room are not walls."""
import fitz

from pb_residential_wall_segments import walls_among, without_beams, without_breakfast_bars, without_furniture

MM = 35.277778


def pt(*v):
    return [q / MM for q in v]


def seg(x0, y0, x1, y1, t=110.0, **k):
    return {"start": pt(x0, y0), "end": pt(x1, y1), "thickness_mm": t, **k}


def room(x0, y0, x1, y1):
    return {"polygon_pdf_pts": [pt(x0, y0), pt(x1, y0), pt(x1, y1), pt(x0, y1)]}


ROOMS = [room(0, 0, 6000, 5000), room(6110, 0, 9000, 5000)]
OUTER = {"outer_ring_pdf_pts": [pt(0, 0), pt(9000, 0), pt(9000, 5000), pt(0, 5000)]}
HOUSE = [seg(-55, -55, 9055, -55), seg(-55, 5055, 9055, 5055), seg(-55, 0, -55, 5000), seg(9055, 0, 9055, 5000), seg(6055, 0, 6055, 5000)]


def page(draw):
    doc = fitz.open()
    p = doc.new_page(width=300, height=200)
    draw(p)
    return p.get_drawings()


def line(p, x0, y0, x1, y1, **k):
    p.draw_line(pt(x0, y0), pt(x1, y1), width=0.3, **k)


def test_a_beam_in_two_broken_lines_is_cut_off_the_wall_it_runs_on_from():
    def draw(p):
        for x in (2945, 3055):
            line(p, x, 0, x, 3000, dashes="[4 2] 0")
            line(p, x, 3000, x, 5000)
    (left,) = without_beams([seg(3000, 0, 3000, 5000)], page(draw), MM)
    assert abs(left["start"][1] * MM - 3000) < 60 and abs(left["end"][1] * MM - 5000) < 1


def test_one_broken_line_or_a_filled_wall_under_it_changes_nothing():
    def one(p):
        line(p, 2945, 0, 2945, 5000, dashes="[4 2] 0")
        line(p, 3055, 0, 3055, 5000)

    def filled(p):
        p.draw_rect(fitz.Rect(*pt(2945, 0, 3055, 5000)), fill=(.3, .3, .3), color=None)
        for x in (2945, 3055):
            line(p, x, 0, x, 5000, dashes="[4 2] 0")
    wall = seg(3000, 0, 3000, 5000)
    assert without_beams([wall], page(one), MM) == [wall] == without_beams([wall], page(filled), MM)


def test_a_sofa_and_a_pillow_are_left_out_and_a_nib_stays():
    sofa, pillow, nib = seg(2000, 2500, 3000, 2500, 240.0), seg(0, 1500, 480, 1500, 60.0), seg(6000, 3000, 5400, 3000)
    assert without_furniture([*HOUSE, sofa, pillow, nib], ROOMS, OUTER, MM) == [*HOUSE, nib]


def test_a_thick_wall_that_meets_others_and_one_filled_in_solid_stay():
    pier, shaft = seg(0, 1500, 900, 1500, 240.0), seg(3000, 2000, 3800, 2000, 240.0)
    solid = page(lambda p: p.draw_rect(fitz.Rect(*pt(3000, 1880, 3800, 2120)), fill=(.5, .5, .5), color=None))
    assert walls_among([*HOUSE, pier, shaft], solid, ROOMS, OUTER, MM) == [*HOUSE, pier, shaft]
    assert walls_among([*HOUSE, pier, shaft], [], ROOMS, OUTER, MM) == [*HOUSE, pier]


def test_a_wall_is_judged_by_its_longest_piece():
    stair = seg(2000, 2500, 5000, 2500, 298.0, main_thickness_mm=110.0)
    assert stair in without_furniture([*HOUSE, stair], ROOMS, OUTER, MM)


def test_a_breakfast_bar_along_a_bench_is_not_a_wall_and_the_wall_behind_a_bench_is():
    bench = {"kind": "kitchen_bench", "source": "drawn", "bounds_pt": pt(3000, 2000, 6000, 2600)}
    bar, behind = seg(3000, 1850, 6000, 1850, 300.0), seg(6055, 0, 6055, 5000, 240.0)
    assert without_breakfast_bars([bar, behind], ROOMS, [bench], MM) == [behind]
    assert without_breakfast_bars([dict(bar, thickness_mm=110.0)], ROOMS, [bench], MM) == [dict(bar, thickness_mm=110.0)]
    side = {"kind": "kitchen_bench", "source": "drawn", "bounds_pt": pt(5400, 1000, 6000, 4000)}
    assert without_breakfast_bars([behind], ROOMS, [side], MM) == [behind]
