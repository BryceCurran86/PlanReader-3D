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
    got = rooms_from_wall_cells(merged, cells(openings=[]), NAMES, mm_per_pt=MM)
    assert [r["display_name"] for r in got] == ["BED 1 / LIVING"] and abs(got[0]["area_m2"] - 24.6) < 0.3


def test_a_space_traced_on_its_own_runs_to_its_walls_and_a_kept_one_is_never_parted():
    one = [region(0, 98, "BED 1"), region(104, 202, "LIVING", "outlined-region-2")]
    got = rooms_from_wall_cells(one, cells(), NAMES, mm_per_pt=MM)
    assert [(r["region_id"], r["display_name"], round(r["area_m2"], 2)) for r in got] == [
        ("outlined-region-1", "BED 1", 12.25), ("outlined-region-2", "LIVING", 12.25)]
    merged = [region(0, 202.6, "BED 1 / LIVING")]
    assert rooms_from_wall_cells(merged, cells(), NAMES, mm_per_pt=MM, keep={"outlined-region-1"}) == merged


def test_a_named_room_nothing_traced_is_added_and_an_unnamed_one_is_named():
    got = rooms_from_wall_cells([region(0, 98)], cells(), NAMES, mm_per_pt=MM)
    assert [(r["display_name"], r["region_id"]) for r in got] == [("BED 1", "outlined-region-1"), ("LIVING", "wall-cell-region-1")]
    assert round(got[0]["area_m2"], 2) == 12.25


def test_a_bathroom_read_in_pieces_is_one_room():
    parts = [dict(region(0, 98), polygon_pdf_pts=[[1, 1], [98, 1], [98, 30], [1, 30]], area_m2=3.4),
             dict(region(0, 98, "BATH", "outlined-region-2"), polygon_pdf_pts=[[1, 33], [80, 33], [80, 98], [1, 98]], area_m2=6.3)]
    got = rooms_from_wall_cells(parts, cells(), [("BATH", 50.0, 50.0)], mm_per_pt=MM)
    assert [(r["region_id"], r["display_name"], round(r["area_m2"], 2)) for r in got] == [("outlined-region-2", "BATH", 12.25)]


def test_an_open_plan_keeps_its_rooms_and_the_bites_out_of_them_are_filled():
    from shapely.geometry import Polygon

    bitten = [[1, 1], [40, 1], [40, 60], [46, 60], [46, 1], [99, 1], [99, 99], [1, 99]]      # a 210 mm slot where an arrow is drawn
    two = [dict(region(0, 98, "LIVING"), polygon_pdf_pts=bitten), region(103, 201, "ENTRY", "outlined-region-2")]
    got = rooms_from_wall_cells(two, cells(openings=[]), [("LIVING", 20.0, 50.0), ("ENTRY", 150.0, 50.0)], mm_per_pt=MM)
    a, b = (Polygon(r["polygon_pdf_pts"]) for r in got)
    assert [r["display_name"] for r in got] == ["LIVING", "ENTRY"]
    assert a.area > 9900 and a.intersection(b).area < 1.0


def test_a_robe_narrower_than_a_room_counts_when_its_name_is_printed_in_it():
    robe = [box(0, 0, 60, 18)]
    assert wall_cells(robe, [], mm_per_pt=MM, wall_stroke_pt=0.4) == []
    assert len(wall_cells(robe, [], mm_per_pt=MM, wall_stroke_pt=0.4, names=[("ROBE", 30.0, 9.0)])) == 1
    assert wall_cells(robe, [], mm_per_pt=MM, wall_stroke_pt=0.4, names=[("BED 1", 30.0, 9.0)]) == []


def test_a_door_that_stops_just_short_of_the_wall_end_still_closes_the_room():
    short = [{"bounds_pdf_pts": [100, 31.0, 102.6, 52.4], "axis": "vertical"}]
    assert len(cells(openings=short)) == 2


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


def solid(x0, y0, x1, y1):
    from shapely.geometry import box as shape

    return shape(x0, y0, x1, y1)


# a 5,250 x 3,500 mm living room in solid 245 mm walls, a wide door on its right side, a balcony beyond; shapes are a hair apart
SOLID = [solid(-7, -7, 157, 0), solid(-7, 100.3, 157, 107), solid(-7, 0.3, 0, 100), solid(150, 0.3, 157, 10), solid(150, 90, 157, 100)]
WIDE_DOOR = [{"bounds_pdf_pts": [151, 10.4, 154, 89.8], "axis": "vertical"}]
UNIT = [("LIVING", 60.0, 50.0), ("BATH", 20.0, 20.0), ("PRIVATE OPEN SPACE", 200.0, 50.0)]


def test_a_balcony_is_parted_from_the_living_room_at_the_wide_door():
    spaces = wall_cells([], WIDE_DOOR, mm_per_pt=MM, wall_stroke_pt=0.7, solid_walls=SOLID)
    assert len(spaces) == 1 and abs(spaces[0].area - 15000) < 400
    merged = dict(region(0, 250, "LIVING"), polygon_pdf_pts=[[0, 0], [250, 0], [250, 100], [0, 100]])
    bath = dict(region(0, 40, "BATH", "outlined-region-2"), polygon_pdf_pts=[[3, 3], [40, 3], [40, 40], [3, 40]])
    got = rooms_from_wall_cells([merged], spaces, UNIT[::2], mm_per_pt=MM)
    assert [r["display_name"] for r in got] == ["LIVING", "PRIVATE OPEN SPACE"]
    assert abs(got[0]["area_m2"] - 18.4) < 0.6 and abs(got[1]["area_m2"] - 11.6) < 0.8
    living = next(r for r in rooms_from_wall_cells([bath], spaces, UNIT[:2], mm_per_pt=MM) if r["region_id"] == "wall-cell-region-1")
    assert living["display_name"] == "LIVING" and living["interior_hole_rings_pdf_pts"] == [] and living["area_m2"] < 16.9


def test_the_unit_title_is_not_a_room_and_private_open_space_is():
    words = [(0, 0, 30, 8, "2", 1, 0, 0), (32, 0, 60, 8, "BED", 1, 0, 1), (62, 0, 90, 8, "UNIT", 1, 0, 2),
             (0, 20, 40, 28, "PRIVATE", 2, 0, 0), (0, 30, 40, 38, "OPEN", 2, 1, 0), (0, 40, 40, 48, "SPACE", 2, 2, 0)]
    assert [n[0] for n in printed_room_names(words, _OUTLINED_ROOM_RE)] == ["PRIVATE OPEN SPACE"]


def test_walls_drawn_filled_and_outlined_do_not_give_a_room_twice():
    from shapely.geometry import box as solid

    t = 3.0
    walls = [solid(-t, -t, 205.6, 0), solid(-t, 100, 205.6, 100 + t), solid(-t, -t, 0, 100 + t), solid(202.6, -t, 205.6, 100 + t), solid(100, 0, 102.6, 30),
             solid(100, 53.4, 102.6, 100)]
    both = wall_cells(WALLS, DOOR, mm_per_pt=MM, wall_stroke_pt=0.4, solid_walls=walls)
    assert len(both) == 2
    got = rooms_from_wall_cells([region(0, 202.6, "BED 1 / LIVING")], both + both, NAMES, mm_per_pt=MM)
    assert sorted(r["display_name"] for r in got) == ["BED 1", "LIVING"]


def test_a_name_printed_in_the_space_beats_one_printed_next_door():
    got = rooms_from_wall_cells([region(0, 98, "ALFRESCO"), region(104, 202, "LIVING", "outlined-region-2")], [], NAMES, mm_per_pt=MM)
    assert [r["display_name"] for r in got] == ["BED 1", "LIVING"]
    borrowed = rooms_from_wall_cells([region(0, 98, "LIVING"), region(104, 202, "LIVING", "outlined-region-2")], [], NAMES[1:], mm_per_pt=MM)
    assert [r["role"] for r in borrowed] == ["unclassified_enclosed_region", "named_region"]


def test_an_outline_drawn_on_the_floor_does_not_split_the_room():
    garage = [box(0, 0, 170, 170), box(20, 20, 90, 150)]              # a roller door's track drawn on the garage floor
    spaces = wall_cells(garage, [], mm_per_pt=MM, wall_stroke_pt=0.4)
    parts = [dict(region(0, 98), polygon_pdf_pts=[[95, 1], [169, 1], [169, 169], [95, 169]]),
             dict(region(0, 98, "GARAGE", "outlined-region-2"), polygon_pdf_pts=[[21, 21], [89, 21], [89, 149], [21, 149]])]
    got = rooms_from_wall_cells(parts, spaces, [("GARAGE", 60.0, 60.0)], mm_per_pt=MM)
    assert [(r["display_name"], round(r["area_m2"], 1), r["interior_hole_rings_pdf_pts"]) for r in got] == [("GARAGE", 35.4, [])]


def test_an_entry_read_apart_from_the_living_room_stays_its_own_room():
    two = [region(0, 98), region(103, 201, None, "outlined-region-2")]
    got = rooms_from_wall_cells(two, cells(openings=[]), [("LIVING", 20.0, 50.0), ("ENTRY", 150.0, 50.0)], mm_per_pt=MM)
    assert sorted(r["display_name"] for r in got) == ["ENTRY", "LIVING"]


def test_a_hall_is_kept_when_a_wider_reading_lies_over_it():
    from shapely.geometry import box as shape
    from pb_residential_room_cells import _without_outlines_on_the_floor

    hall, over = shape(0, 0, 100, 20), shape(0, 0, 100, 80)
    assert len(_without_outlines_on_the_floor([hall, over], lambda s: [])) == 2


def test_a_space_that_closed_round_two_bedrooms_and_their_hall_is_parted_along_its_own_walls():
    from pb_residential_room_cells import bedrooms_parted

    # 7 m wide: a 1.5 m hall across the top, two bedrooms under it, each open to the hall by a gap nobody read as a door
    k = lambda v: v / MM
    lines = [((0, 0), (7000, 0)), ((7000, 0), (7000, 5000)), ((7000, 5000), (0, 5000)), ((0, 5000), (0, 0)),
             ((0, 1500), (2400, 1500)), ((3200, 1500), (3800, 1500)), ((4600, 1500), (7000, 1500)), ((3500, 1500), (3500, 5000))]
    drawn = [seg(tuple(map(k, a)), tuple(map(k, b))) for a, b in lines]
    names = [("BED 1", k(1700), k(3200)), ("BED 2", k(5300), k(3200))]
    whole = {"region_id": "r1", "labels": ["BED 1", "BED 2"], "display_name": "BED 1 / BED 2", "role": "named_region", "area_m2": 35.0,
             "polygon_pdf_pts": [[0, 0], [k(7000), 0], [k(7000), k(5000)], [0, k(5000)]]}
    living = region(k(7100), k(11000), "LIVING", "r2")
    part = lambda names: bedrooms_parted([whole, living], drawn, [], names, _OUTLINED_ROOM_RE, mm_per_pt=MM, wall_stroke_pt=0.4)
    got = {r["display_name"]: r["area_m2"] for r in part(names) if r is not living}
    assert set(got) == {"BED 1", "BED 2", "HALL (no name on plan)"}
    assert abs(got["BED 1"] - 12.25) < 0.2 and abs(got["HALL (no name on plan)"] - 10.5) < 0.3 and abs(sum(got.values()) - 35.0) < 0.3
    assert part(names[:1]) == [whole, living], "one bedroom open to its hall is left as it was read"
