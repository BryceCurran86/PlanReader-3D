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
