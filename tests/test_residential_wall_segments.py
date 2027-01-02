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


HALL = [room(0, 0, 6000, 2400), room(0, 2510, 2400, 5000), room(2510, 2510, 6000, 5000), room(6110, 0, 9000, 2400), room(6110, 2510, 9000, 5000)]
PARTITIONS = [seg(-55, 2455, 6055, 2455), seg(2455, 2510, 2455, 5000), seg(6055, 0, 6055, 2400), seg(6055, 2510, 6055, 5000), seg(6110, 2455, 9055, 2455)]


def _drawn(walls, filled=False, width=1.2):
    """Walls as the plan draws them, filled in or as two heavy lines."""
    def draw(p):
        for w in walls:
            (x0, y0), (x1, y1) = ([v * MM for v in w[k]] for k in ("start", "end"))
            r = fitz.Rect(*pt(min(x0, x1) - 55 * (x0 == x1), min(y0, y1) - 55 * (y0 == y1), max(x0, x1) + 55 * (x0 == x1), max(y0, y1) + 55 * (y0 == y1)))
            p.draw_rect(r, fill=(.5, .5, .5) if filled else None, color=(0, 0, 0), width=width)
    return page(draw)


def test_an_empty_strip_in_a_room_is_furniture_where_the_plan_fills_its_walls_in():
    couch, nib = seg(1000, 1000, 2000, 1000), seg(4000, 0, 4000, 900)
    drawings = [*_drawn([*PARTITIONS, nib], filled=True), *_drawn([couch])]
    assert without_furniture([*PARTITIONS, nib, couch], HALL, None, MM, drawings) == [*PARTITIONS, nib]


def test_a_strip_in_a_much_lighter_pen_is_furniture_where_walls_are_left_empty():
    couch, nib = seg(1000, 1000, 2000, 1000), seg(4000, 0, 4000, 900)
    drawings = [*_drawn([*PARTITIONS, nib]), *_drawn([couch], width=0.3)]
    assert without_furniture([*PARTITIONS, nib, couch], HALL, None, MM, drawings) == [*PARTITIONS, nib]


def test_the_low_wall_of_a_stair_is_a_wall_though_it_is_left_empty():
    low = seg(1000, 800, 3600, 800)
    treads = page(lambda p: [line(p, x, 855, x, 1800) for x in range(1000, 3600, 250)])
    drawings = [*_drawn(PARTITIONS, filled=True), *_drawn([low], width=0.5)]
    assert low not in without_furniture([*PARTITIONS, low], HALL, None, MM, drawings)
    assert low in without_furniture([*PARTITIONS, low], HALL, None, MM, [*drawings, *treads])


def test_walls_filled_in_one_go_are_each_filled():
    def draw(p):
        shape = p.new_shape()
        for r in ((0, 100, 1000, 200), (3000, 3000, 3110, 4000)):
            shape.draw_rect(fitz.Rect(*pt(*r)))
        shape.finish(fill=(.5, .5, .5), color=None)
        shape.commit()
    from pb_residential_wall_segments import _solid_shapes
    got = _solid_shapes(page(draw), MM)
    assert abs(sum(q.area for q in got) * MM * MM - (1000 * 100 + 110 * 1000)) < 3000
