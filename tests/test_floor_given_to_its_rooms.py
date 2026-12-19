"""Floor behind beds and benches belongs to the room; a space with wall all round it is a cupboard; a line alone is no wall."""
from types import SimpleNamespace

from pb_residential_room_cells import floor_given_to_its_rooms
from pb_residential_takeoff_schedule import build_takeoff_schedule, unread_floor

MM = 20.0                                                                                # 1 pt is 20 mm; the space inside is 400 x 300 pt
OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [400, 0], [400, 300], [0, 300]]}


def room(x0, y0, x1, y1, rid="r1"):
    return {"region_id": rid, "role": "named_region", "display_name": "BED 1", "labels": ["BED 1"], "area_m2": round((x1 - x0) * (y1 - y0) * (MM / 1000) ** 2, 3),
            "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def line(x0, y0, x1, y1):
    return {"type": "s", "width": 1.0, "color": (0, 0, 0), "items": [("l", SimpleNamespace(x=x0, y=y0), SimpleNamespace(x=x1, y=y1))]}


def given(regions, drawings=(), words=(), **kw):
    return floor_given_to_its_rooms(OUTER, regions, words, list(drawings), [], mm_per_pt=MM, wall_stroke_pt=1.0, **kw)


def test_a_bite_behind_the_bed_goes_back_to_the_room():
    out = given([room(0, 0, 400, 250)])
    assert len(out) == 1 and abs(out[0]["area_m2"] - 48.0) < 0.1 and abs(out[0]["floor_given_back_m2"] - 8.0) < 0.1
    assert unread_floor(OUTER, out, MM) == []


def test_a_bench_drawn_with_one_line_is_still_that_rooms_floor():
    out = given([room(0, 0, 400, 270)], [line(0, 270, 400, 270)])
    assert len(out) == 1 and abs(out[0]["area_m2"] - 48.0) < 0.2


def test_a_space_behind_a_wall_is_a_cupboard_named_from_the_plan():
    walls = [line(0, 260, 400, 260), line(0, 266, 400, 266), line(0, 260, 0, 266), line(400, 260, 400, 266)]
    out = given([room(0, 0, 400, 260)], walls, words=[(195, 280, 205, 286, "LIN'", 0, 0, 0)])
    assert [r["display_name"] for r in out] == ["BED 1", "LINEN"]
    assert abs(out[0]["area_m2"] - 41.6) < 0.01                                            # the room itself is untouched


def test_a_large_closed_space_with_no_name_is_left_for_review_and_a_figured_room_is_not_changed():
    walls = [line(0, 100, 400, 100), line(0, 106, 400, 106), line(0, 100, 0, 106), line(400, 100, 400, 106)]
    out = given([room(0, 0, 400, 100)], walls)
    assert len(out) == 1 and unread_floor(OUTER, out, MM)
    assert given([room(0, 0, 400, 250)], keep={"r1"})[0]["area_m2"] == 40.0


def test_a_stair_is_listed_and_not_called_unread_floor():
    stair = {"bbox_pdf_pts": [300, 200, 400, 300], "area_m2": 4.0}
    out = given([{**room(0, 0, 400, 200)}, room(0, 200, 300, 300, "r2")], stairs=[stair])
    assert sum(r["area_m2"] for r in out) < 44.1 and unread_floor(OUTER, out, MM, [stair]) == []
    rows = build_takeoff_schedule({"measurements": {"mm_per_pt": MM}}, regions=out, outer_wall=OUTER, stairs=[stair])["rows"]
    assert [(r["quantity"], r["trades"]) for r in rows if r["key"] == "stair_space"] == [(4.0, [])]
