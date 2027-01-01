"""Floor behind beds and benches belongs to the room; a space with wall all round it is a cupboard; a line alone is no wall."""
from types import SimpleNamespace

import pytest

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


def test_a_space_with_no_name_joins_the_room_it_is_open_to_or_holds_the_totals():
    nameless = {**room(0, 250, 400, 300, "r2"), "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region"}
    out = given([room(0, 0, 400, 250), nameless])
    assert [r["region_id"] for r in out] == ["r1"] and abs(out[0]["area_m2"] - 48.0) < 0.1
    walls = [line(0, 100, 400, 100), line(0, 106, 400, 106), line(0, 100, 0, 106), line(400, 100, 400, 106)]
    big = {**nameless, "polygon_pdf_pts": [[0, 106], [400, 106], [400, 300], [0, 300]]}
    out = given([room(0, 0, 400, 100), big], walls)
    assert [r["role"] for r in out] == ["named_region", "unclassified_enclosed_region"]
    checks = build_takeoff_schedule({"measurements": {"mm_per_pt": MM}}, regions=out, outer_wall=OUTER)["checks"]
    assert [c["passed"] for c in checks if c["check"] == "Rooms fill the space inside the outer wall"] == [False]


def test_a_room_number_missed_on_the_whole_sheet_is_read_close_up_and_named_from_the_key():
    import fitz

    from pb_residential_room_cells import rooms_named_from_the_key

    page = fitz.open().new_page(width=400, height=300)
    blank = lambda rid, x0, x1: {**room(x0, 0, x1, 100, rid), "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region"}
    reads = {"a": ("9", 0.99), "b": ("5", 0.6)}
    seen = []

    def engine(image):
        seen.append(image.shape)
        text, sure = reads["a" if len(seen) == 1 else "b"]
        h, w = image.shape[:2]
        return SimpleNamespace(txts=[text], scores=[sure], boxes=[[[w / 2 - 2, h / 2 - 2], [w / 2 + 2, h / 2 - 2], [w / 2 + 2, h / 2 + 2], [w / 2 - 2, h / 2 + 2]]])

    out = rooms_named_from_the_key(page, [blank("a", 0, 100), blank("b", 100, 200)], {"9": "BATHROOM", "5": "LAUNDRY"}, engine)
    assert [(r["display_name"], r["role"]) for r in out] == [("BATHROOM", "named_region"), ("Unlabelled region", "unclassified_enclosed_region")]
    assert rooms_named_from_the_key(page, [blank("a", 0, 100)], {}, engine)[0]["role"] == "unclassified_enclosed_region"


def test_a_court_open_to_the_sky_is_no_indoor_floor_and_has_no_ceiling():
    from pb_residential_materials_measurements import compute_independent_residential_measurements

    named = lambda r, name: {**r, "display_name": name, "labels": [name]}
    rooms = [named(room(0, 0, 400, 200), "LIVING"), named(room(0, 200, 400, 300, "r2"), "WINTER COURT")]
    m = compute_independent_residential_measurements(rooms, openings=[], mm_per_pt=MM, wall_height_mm=2700)
    rows = {r["key"]: r["quantity"] for r in build_takeoff_schedule({"measurements": m}, regions=rooms, outer_wall=OUTER)["rows"]}
    assert rows["ceiling"] == 32.0 and 31.0 < rows["floor"] < 33.0 and rows["open_court"] == 16.0


def test_a_space_larger_than_the_room_beside_it_is_not_added_to_that_room():
    out = given([room(0, 0, 400, 100)])                                                   # 16 m2 read, 32 m2 lying open beside it: a void or an unread room
    assert out[0]["area_m2"] == 16.0 and "floor_given_back_m2" not in out[0]
    assert unread_floor(OUTER, out, MM)                                                   # and it holds the floor total instead
    small = given([room(0, 0, 100, 100), room(100, 0, 400, 300, "r2")])                   # 4 m2 read and 8 m2 left: under a room's size, still given
    assert abs(sum(r["area_m2"] for r in small) - 48.0) < 0.2


def test_a_void_still_takes_the_open_space_round_its_name():
    void = {**room(0, 0, 400, 100), "display_name": "VOID", "labels": ["VOID"]}
    assert abs(given([void])[0]["area_m2"] - 48.0) < 0.1


def test_floor_beyond_a_thin_wall_is_not_joined_to_the_room_by_a_hair():
    """The thin wall between them stops a hair short of the end: that is no way through. The other room is open to that floor."""
    from shapely.geometry import Polygon, box

    left, right = room(0, 0, 196, 300, "a"), room(250, 0, 400, 200, "b")
    a, b = given([left, right], solid_walls=[box(196, 0.05, 201, 300), box(250, 200, 400, 300)])[:2]
    assert Polygon(a["polygon_pdf_pts"]).is_valid and a["area_m2"] == left["area_m2"]
    assert b["area_m2"] > right["area_m2"] + 5.0


def test_a_shower_behind_its_glass_screen_goes_back_to_the_bathroom():
    """The screen is as thick as a thin wall, and the bathroom runs on past it only in a sliver 35 mm wide along the outer wall."""
    from shapely.geometry import box

    # in mm: the shower is 985 x 1,205, the screen 50 thick, and the bedroom is across a wall from both rooms
    pts = lambda *mm: [[x / MM, y / MM] for x, y in mm]
    bath = {**room(0, 0, 150, 64.5), "display_name": "BATH", "labels": ["BATH"], "area_m2": 2.571,
            "polygon_pdf_pts": pts((0, 1255), (0, 1290), (3000, 1290), (3000, 0), (1035, 0), (1035, 1255))}
    bed = {**room(0, 70, 150, 200, "r2")}
    outer = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [150, 0], [150, 200], [0, 200]]}
    screen = [box(*(v / MM for v in b)) for b in ((985, 0, 1035, 1255), (0, 0, 985, 50), (0, 1290, 3000, 1400))]
    out = floor_given_to_its_rooms(outer, [bath, bed], [], [], [], mm_per_pt=MM, wall_stroke_pt=1.0, solid_walls=screen)
    assert [r["display_name"] for r in out] == ["BATH", "BED 1"]
    assert out[0]["area_m2"] == pytest.approx(3.79, abs=0.06) and out[1]["area_m2"] == bed["area_m2"]


def test_a_room_whose_outline_crosses_itself_holds_the_floor_total():
    good = room(0, 0, 200, 300, "a")
    crossed = {**room(200, 0, 400, 300, "b"), "display_name": "LAUNDRY", "labels": ["LAUNDRY"], "polygon_pdf_pts": [[200, 0], [400, 300], [400, 0], [200, 300]]}
    takeoff = {"measurements": {"floor_measurements": [{"region_id": "a", "display_name": "BED 1", "finished_installation_area_m2": 24.0}]}}
    row = next(r for r in build_takeoff_schedule(takeoff, regions=[good, crossed])["rows"] if r["key"] == "floor")
    assert row["status"] == "Needs review" and "LAUNDRY" in row["note"]


def test_unnamed_floor_reached_only_through_an_open_passage_is_part_of_the_room_it_opens_into():
    def read(category, x1=400):
        walls = [line(0, 200, 180, 200), line(0, 206, 180, 206), line(220, 200, x1, 200), line(220, 206, x1, 206),
                 line(180, 200, 180, 206), line(220, 200, 220, 206), line(0, 200, 0, 206), line(x1, 200, x1, 206)]
        opening = {"opening_category": category, "axis": "horizontal", "bounds_pdf_pts": [180, 200, 220, 206]}
        return floor_given_to_its_rooms(OUTER, [room(0, 0, 400, 200)], (), walls, [opening], mm_per_pt=MM, wall_stroke_pt=1.0)

    (joined,) = read("open_passage")
    assert abs(joined["area_m2"] - (32.0 + 15.04 + 0.1)) < 0.2                             # both floors and the threshold, not the wall between
    assert read("door")[0]["area_m2"] < 32.1                                               # a door closes a room of its own: left for review


def test_a_table_with_floor_all_round_it_is_no_cupboard():
    table = [line(150, 100, 250, 100), line(250, 100, 250, 160), line(250, 160, 150, 160), line(150, 160, 150, 100)]
    table += [line(147, 97, 253, 97), line(253, 97, 253, 163), line(253, 163, 147, 163), line(147, 163, 147, 97)]
    bed = {**room(0, 0, 400, 300), "interior_hole_rings_pdf_pts": [[[146, 96], [254, 96], [254, 164], [146, 164]]]}
    bed["area_m2"] -= 108 * 68 * 0.0004
    out = given([bed], table)
    assert [r["display_name"] for r in out] == ["BED 1"]
    unnamed = {**bed, "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region"}
    assert not [r for r in given([unnamed], table) if r["display_name"].startswith("CUPBOARD")]


def door(x0, y0, x1, y1, n):
    return {"opening_id": n, "opening_category": "door", "bounds_pdf_pts": [x0, y0, x1, y1]}


def test_a_closed_space_three_rooms_open_into_is_the_hall_between_them():
    rooms = [room(0, 0, 130, 200), room(136, 0, 264, 200, "r2"), room(270, 0, 400, 200, "r3")]
    walls = [line(0, 200, 400, 200), line(0, 206, 400, 206), line(0, 200, 0, 206), line(400, 200, 400, 206)]
    walls += [line(x, 0, x, 200) for x in (130, 136, 264, 270)]
    doors = [door(x, 200, x + 41, 206, f"d{x}") for x in (40, 180, 310)]
    read = lambda some: floor_given_to_its_rooms(OUTER, rooms, [], walls, some, mm_per_pt=MM, wall_stroke_pt=1.0)
    (hall,) = [r for r in read(doors) if r["display_name"].startswith("HALL")]
    assert abs(hall["area_m2"] - 400 * 94 * 0.0004) < 0.3
    assert len(read(doors[:2])) == 3


def test_a_basements_thick_wall_is_not_floor_and_a_passage_beside_it_is():
    ring = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [1000, 0], [1000, 800], [0, 800]]}
    assert unread_floor(ring, [room(30, 30, 970, 770)], MM) == []                       # 600 mm of concrete all round
    assert sum(u["area_m2"] for u in unread_floor(ring, [room(30, 30, 920, 770)], MM)) > 10
