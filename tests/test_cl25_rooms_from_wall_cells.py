"""CL21/CL22/CL25: a merged space is parted by its walls and openings; a space already traced on its own is left as it was."""
from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import printed_room_names, rooms_from_wall_cells, wall_cells

MM = 35.0


def box(x0, y0, x1, y1):
    c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return {"type": "s", "color": (0, 0, 0), "width": 0.4, "items": [("l", c[k], c[(k + 1) % 4]) for k in range(4)]}


def seg(a, b):
    return {"type": "s", "color": (0, 0, 0), "width": 0.4, "items": [("l", a, b)]}


# two rooms each 3,500 x 3,500 mm with a 90 mm wall between them and an 820 mm doorway in it
WALLS = [box(0, 0, 202.6, 100), seg((100, 0), (100, 30)), seg((102.6, 0), (102.6, 30)), seg((100, 53.4), (100, 100)), seg((102.6, 53.4), (102.6, 100)),
         seg((100, 30), (102.6, 30)), seg((100, 53.4), (102.6, 53.4))]
DOOR = [{"bounds_pdf_pts": [100, 30, 102.6, 53.4], "axis": "vertical"}]
NAMES = [("BED 1", 50.0, 50.0), ("LIVING", 150.0, 50.0)]


def region(x0, x1, name=None, rid="outlined-region-1"):
    return {"region_id": rid, "labels": [name] if name else [], "display_name": name or "Unlabelled region 1 — review",
            "role": "named_region" if name else "unclassified_enclosed_region", "area_m2": round((x1 - x0) * 100 * (MM / 1000) ** 2, 3),
            "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 100], [x0, 100]]}


def cells(openings=DOOR):
    return wall_cells(WALLS, openings, mm_per_pt=MM, wall_stroke_pt=0.4)


def test_a_merged_space_is_parted_at_the_doorway():
    got = rooms_from_wall_cells([region(0, 202.6, "BED 1 / LIVING")], cells(), NAMES, mm_per_pt=MM)
    assert sorted((r["display_name"], round(r["area_m2"], 2)) for r in got) == [("BED 1", 12.25), ("LIVING", 12.25)]
    assert len({r["region_id"] for r in got}) == 2


def test_an_unread_doorway_parts_nothing():
    merged = [region(0, 202.6, "BED 1 / LIVING")]
    assert rooms_from_wall_cells(merged, cells(openings=[]), NAMES, mm_per_pt=MM) == merged


def test_a_space_traced_on_its_own_keeps_its_shape_and_a_kept_one_is_never_parted():
    one = [region(0, 98, "BED 1"), region(104, 202, "LIVING", "outlined-region-2")]
    assert rooms_from_wall_cells(one, cells(), NAMES, mm_per_pt=MM) == one
    merged = [region(0, 202.6, "BED 1 / LIVING")]
    assert rooms_from_wall_cells(merged, cells(), NAMES, mm_per_pt=MM, keep={"outlined-region-1"}) == merged


def test_a_named_room_nothing_traced_is_added_and_an_unnamed_one_is_named():
    got = rooms_from_wall_cells([region(0, 98)], cells(), NAMES, mm_per_pt=MM)
    assert [(r["display_name"], r["region_id"]) for r in got] == [("BED 1", "outlined-region-1"), ("LIVING", "wall-cell-region-1")]
    assert got[0]["polygon_pdf_pts"] == region(0, 98)["polygon_pdf_pts"]


def test_numbers_stay_with_their_room_and_notes_are_not_names():
    words = [(0, 0, 20, 8, "BED", 1, 0, 0), (22, 0, 30, 8, "01", 1, 0, 1), (0, 20, 10, 28, "TO", 2, 0, 0), (12, 20, 40, 28, "GARAGE", 2, 0, 1)]
    assert [n[0] for n in printed_room_names(words, _OUTLINED_ROOM_RE)] == ["BED 01"]


def test_the_finish_under_a_room_name_goes_with_that_room():
    from pb_residential_ingestion_suite import _FLOOR_FINISH_HINT_RE
    from pb_residential_room_cells import printed_finishes

    words = [(40, 56, 60, 64, "CARPET", 1, 0, 0), (140, 56, 160, 64, "TILES", 2, 0, 0),
             (20, 90, 30, 94, "TILES", 3, 0, 0), (20, 10, 30, 14, "TIMBER", 4, 0, 0), (32, 10, 50, 14, "FRAME", 4, 0, 1), (52, 10, 70, 14, "WALL", 4, 0, 2)]
    finishes = printed_finishes(words, _FLOOR_FINISH_HINT_RE)
    assert [f[0] for f in finishes] == ["CARPET", "TILES", "TILES"]
    got = rooms_from_wall_cells([region(0, 202.6, "BED 1 / LIVING")], cells(), NAMES, mm_per_pt=MM, finishes=finishes)
    assert {r["display_name"]: r["finish_hints"] for r in got} == {"BED 1": ["CARPET"], "LIVING": ["TILES"]}


def test_an_added_room_leaves_out_floor_already_counted():
    from shapely.geometry import Polygon

    got = rooms_from_wall_cells([region(0, 106, "BED 1")], cells(), NAMES, mm_per_pt=MM)
    assert [r["display_name"] for r in got] == ["BED 1", "LIVING"]
    a, b = (Polygon(r["polygon_pdf_pts"]) for r in got)
    assert a.intersection(b).area == 0 and b.area > 9500
