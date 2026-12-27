"""Wall tiles measured from the joints drawn on a wet room's elevations."""
import fitz

from pb_residential_wall_tile_elevations import measure_tile_joints, tiles_to_each_room

GREY = (0.6, 0.6, 0.6)
MM = 50 * 25.4 / 72          # 1:50


def _grid(page, x0, foot, wide_mm, high_mm, course=300, gap=None):
    y = 0
    while y <= high_mm:
        at = foot - y / MM
        for a, b in ([(0, wide_mm)] if gap is None else [(0, gap[0]), (gap[1], wide_mm)]):
            page.draw_line((x0 + a / MM, at), (x0 + b / MM, at), color=GREY, width=0.4)
        y += course
    for k in range(1, int(wide_mm // 600) + 1):
        page.draw_line((x0 + (600 * k - 200) / MM, foot), (x0 + (600 * k - 200) / MM, foot - high_mm / MM), color=GREY, width=0.4)


def _sheet(title="INT. ELEV. 01 - BATH", lift=0, **kw):
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((40, 40), "WALL TILE", fontsize=7)
    _grid(page, 100, 400 - lift, 2400, kw.pop("high", 2700), **kw)
    page.insert_text((105, 425), title, fontsize=9)
    page.insert_text((150, 437), "1:50", fontsize=9)
    return doc


def test_the_drawn_tiles_are_measured_at_the_printed_scale():
    r = measure_tile_joints(_sheet())
    assert abs(r["by_room_m2"]["BATH"] - 2.4 * 2.7) < 0.05


def test_a_pan_in_front_is_bridged_and_a_window_is_not():
    assert abs(measure_tile_joints(_sheet(gap=(1000, 1400)))["total_m2"] - 6.48) < 0.05
    assert abs(measure_tile_joints(_sheet(gap=(700, 1700)))["total_m2"] - 1.4 * 2.7) < 0.05


def test_a_tile_skirting_a_floor_plan_and_an_outside_wall_are_not_wall_tiles():
    assert measure_tile_joints(_sheet(high=90, course=90))["walls"] == []
    assert measure_tile_joints(_sheet(lift=120))["walls"] == []
    assert measure_tile_joints(_sheet(title="NORTH ELEVATION"))["walls"] == []


def test_a_bathroom_with_no_elevation_is_named():
    r = {"by_room_m2": {"BATH": 9.0, "ENS": 5.0}}
    room = lambda n, a: {"display_name": n, "net_wall_area_m2": a}
    assert tiles_to_each_room(r, [room("BATH", 30.0), room("ENSUITE", 4.0), room("BED 1", 40.0)]) == (13.0, [])
    assert tiles_to_each_room({"by_room_m2": {"BATH": 9.0}}, [room("BATH", 30.0), room("ENS", 20.0)])[1] == ["ENS"]
    assert tiles_to_each_room({"by_room_m2": {"BATH": 9.0}}, [room("BATH 1", 30.0), room("BATH 2", 20.0)])[1] == ["BATH 1", "BATH 2"]


def _lettered(turned=False, sheet="INTERNAL ELEVATIONS"):
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((40, 40), "WALL TILES", fontsize=7)
    page.insert_text((600, 560), sheet, fontsize=9)
    for name, x0, wide, foot in (("ENS A", 60, 2400, 400), ("ENS B", 300, 1200, 380), ("STUDY A", 520, 1200, 400)):
        _grid(page, x0, foot, wide, 2400 if foot == 400 else 1800)
        page.insert_text((x0 + wide / MM / 2 - 10, 425), name, fontsize=9)
        page.insert_text((x0 + wide / MM / 2 - 10, 437), "1 : 50", fontsize=9)
    if turned:
        out = fitz.open()
        side = out.new_page(width=595, height=842)
        side.show_pdf_page(side.rect, doc, 0, rotate=90)
        side.set_rotation(90)
        return out
    return doc


def test_views_named_by_room_and_letter_are_walls_on_a_sheet_of_internal_elevations():
    r = measure_tile_joints(_lettered())
    assert [w["title"] for w in r["walls"]] == ["ENS A", "ENS B"]            # tiles over a bath stop short of the floor; a study is no wet room
    assert abs(r["by_room_m2"]["ENS"] - (2.4 * 2.4 + 1.2 * 1.8)) < 0.08
    assert measure_tile_joints(_lettered(sheet="FLOOR PLANS"))["walls"] == []


def test_a_sheet_stored_on_its_side_is_read_as_it_is_shown():
    upright, side = measure_tile_joints(_lettered()), measure_tile_joints(_lettered(turned=True))
    assert abs(upright["total_m2"] - side["total_m2"]) < 0.02 and len(side["walls"]) == 2


def test_a_joint_drawn_in_two_pieces_still_stands_in_its_course():
    from pb_residential_wall_tile_elevations import tiled_by_its_joints

    level = [(100.0, 0.0, 60.0), (120.0, 0.0, 60.0)]
    assert tiled_by_its_joints(level, [(30.0, 100.0, 109.0), (30.0, 109.0, 120.0)], MM) and not tiled_by_its_joints(level, [(30.0, 100.0, 109.0)], MM)


def test_a_line_over_part_of_a_course_closes_only_that_part():
    from pb_residential_wall_tile_elevations import tiled_by_its_joints

    level = [(100.0, 0.0, 90.0), (117.0, 0.0, 90.0), (134.0, 0.0, 90.0), (110.0, 40.0, 55.0)]
    upright = [(x, 100.0, 134.0) for x in (10.0, 30.0, 47.0, 70.0)]
    assert abs(sum(g.area for g in tiled_by_its_joints(level, upright, MM)) - 90.0 * 34.0) < 1.0
