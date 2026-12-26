"""Rooms and doorways of a floor drawn in solid walls, where white painted over a wall cuts each doorway."""
from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")
from shapely.geometry import box

from pb_residential_room_cells import PAINTED_FLOOR_BASIS, rooms_between_painted_walls, rooms_by_their_door
from pb_residential_wall_gap_openings import between_two_walls, gaps_between_solid_walls, pockets_filled

MM = 50.0


def _floor():
    """Two rooms of 5 x 4 m side by side: a door in the wall between them, a window in each outer wall."""
    walls = [box(0, 0, 206, 2), box(0, 82, 206, 84), box(0, 0, 2, 84), box(204, 0, 206, 84), box(102, 0, 104, 30), box(102, 46, 104, 84)]
    door = {"bounds_pdf_pts": [102, 30, 104, 46], "opening_category": "door"}
    outer = {"status": "CANDIDATE", "basis": PAINTED_FLOOR_BASIS, "outer_ring_pdf_pts": [[0, 0], [206, 0], [206, 84], [0, 84], [0, 0]]}
    return walls, door, outer


def _words(*rows):
    return [(x, y, x + 6, y + 3, t, 0, 0, i) for i, (t, x, y) in enumerate(rows)]


def _region(region_id, x0, y0, x1, y1, **more):
    return {"region_id": region_id, "role": "unclassified_enclosed_region", "display_name": "Unlabelled", "labels": [],
            "area_m2": (x1 - x0) * (y1 - y0) * (MM / 1000) ** 2, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], **more}


def test_an_unnamed_piece_of_a_room_becomes_the_whole_room():
    walls, door, outer = _floor()
    words = _words(("APT", 20, 20), ("201", 27, 20))
    rows = rooms_between_painted_walls(outer, [_region("a", 10, 10, 40, 40)], walls, [door], words, mm_per_pt=MM)
    assert sorted(round(r["area_m2"], 1) for r in rows) == [20.0, 20.0]
    named = rooms_by_their_door(rows, [door], words, mm_per_pt=MM, outer_wall=outer)
    assert sorted(r["display_name"] for r in named) == ["MAIN ROOM OF 201 (no name on plan)", "ROOM (no name on plan)"]


def test_a_room_with_a_printed_name_stays_as_read():
    walls, door, outer = _floor()
    bed = _region("a", 2, 2, 102, 82, role="named_region", display_name="BED 1", labels=["BED 1"], name_basis="pdf_text_inside_the_space")
    rows = rooms_between_painted_walls(outer, [bed], walls, [door], (), mm_per_pt=MM)
    assert rows[0] == bed and len(rows) == 2


def test_a_robe_does_not_name_a_whole_flat():
    walls, door, outer = _floor()
    robe = _region("a", 2, 2, 102, 82, role="named_region", display_name="ROBE", labels=["ROBE"], name_basis="pdf_text_inside_the_space")
    assert "ROBE" not in [r["display_name"] for r in rooms_between_painted_walls(outer, [robe], walls, [door], (), mm_per_pt=MM, names=[("ROBE", 20, 60)])]


def test_an_outer_wall_proved_another_way_changes_nothing():
    walls, door, outer = _floor()
    rows = [_region("a", 10, 10, 40, 40)]
    assert rooms_between_painted_walls({**outer, "basis": "other"}, rows, walls, [door], (), mm_per_pt=MM) == rows


def test_a_doorway_nobody_read_leaves_the_two_rooms_as_one():
    walls, _door, outer = _floor()
    rows = rooms_between_painted_walls(outer, [], walls, [], (), mm_per_pt=MM)
    assert len(rows) == 1 and rows[0]["role"] == "unclassified_enclosed_region"


def test_a_white_leaf_shut_in_a_gap_is_a_sliding_door_and_an_empty_gap_is_not():
    walls, _door, _outer = _floor()
    assert gaps_between_solid_walls(walls, [], [], mm_per_pt=MM) == []
    found = gaps_between_solid_walls(walls, [], [], mm_per_pt=MM, leaves=[(102.2, 30, 103.8, 46)])
    assert [(g["gap_kind"], g["gap_width_mm"]) for g in found] == [("leaf_shut_in_the_wall", pytest.approx(800.0, abs=10))]


def test_a_swing_hung_in_the_gap_is_a_door():
    walls, _door, _outer = _floor()
    arc = SimpleNamespace(centre=(103.0, 30.0), radius_pt=15.0)
    assert [g["gap_kind"] for g in gaps_between_solid_walls(walls, [], [arc], mm_per_pt=MM)] == ["between_drawn_jambs"]


def test_a_door_pocket_does_not_split_the_wall_end():
    split = [box(0, 0, 50, 2.6).difference(box(30, 1.0, 50, 1.6))]
    assert [round(g.area) for g in pockets_filled(split, MM)] == [130]


def test_an_open_leaf_is_no_doorway():
    walls, door, _outer = _floor()
    assert between_two_walls(door["bounds_pdf_pts"], walls, MM)
    assert not between_two_walls([104, 29, 118, 31], walls, MM)


def test_lines_that_turn_on_a_rooms_name_stay_on_the_list():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    room = _region("a", 2, 2, 102, 82, role="named_region", display_name="ROOM (no name on plan)", labels=["ROOM"], name_basis="a_door_opens_into_it")
    takeoff = {"skirting": {"total_net_skirting_lm": 12.0}, "measurements": {"mm_per_pt": MM}}
    rows = {r["key"]: r for r in build_takeoff_schedule(takeoff, regions=[room])["rows"]}
    assert (rows["skirting"]["quantity"], rows["skirting"]["status"]) == (12.0, "Needs review")
    assert rows["membrane"]["quantity"] is None and "no name on the plan" in rows["membrane"]["note"]
    named = {**room, "display_name": "BED 1", "labels": ["BED 1"], "name_basis": "pdf_text_inside_the_space"}
    assert "membrane" not in {r["key"] for r in build_takeoff_schedule(takeoff, regions=[named])["rows"]}


NAMES = [("BED 1", 20, 60), ("LIVING", 150, 60)]


def test_one_space_over_two_named_rooms_is_parted_at_the_walls():
    walls, door, outer = _floor()
    both = _region("a", 2, 2, 204, 82, role="named_region", display_name="BED 1 / LIVING", labels=["BED 1", "LIVING"], name_basis="pdf_text_inside_the_space")
    rows = rooms_between_painted_walls(outer, [both], walls, [door], (), mm_per_pt=MM, names=NAMES)
    assert sorted((r["display_name"], round(r["area_m2"], 1)) for r in rows) == [("BED 1", 20.0), ("LIVING", 20.0)]


def test_a_laundry_inside_the_living_space_keeps_its_floor():
    walls, door, outer = _floor()
    both = _region("a", 2, 2, 204, 82, role="named_region", display_name="BED 1 / LIVING", labels=["BED 1", "LIVING"], name_basis="pdf_text_inside_the_space")
    laundry = _region("b", 184, 2, 204, 22, role="named_region", display_name="LDRY", labels=["LDRY"], name_basis="pdf_text_inside_the_space")
    rows = rooms_between_painted_walls(outer, [both, laundry], walls, [door], (), mm_per_pt=MM, names=[*NAMES, ("LDRY", 194, 12)])
    assert sorted((r["display_name"], round(r["area_m2"], 1)) for r in rows) == [("BED 1", 20.0), ("LDRY", 1.0), ("LIVING", 19.0)]


def test_a_round_column_closes_a_wall_and_a_big_dark_disc_does_not():
    from pb_residential_wall_gap_openings import round_columns

    disc = lambda size: {"fill": (0.2, 0.2, 0.2), "rect": (0, 0, size, size), "items": [("c",)] * 4}
    assert len(round_columns([disc(8)], mm_per_pt=MM)) == 1
    assert round_columns([disc(40), {**disc(8), "fill": (1, 1, 1)}, {**disc(8), "items": [("l",)] * 4}], mm_per_pt=MM) == []


def test_a_shower_screens_thin_stub_is_no_wall_for_a_doorway():
    from pb_residential_wall_gap_openings import between_two_walls

    party_wall, stub, wall = box(50, 0, 60, 60), box(27.4, 20, 28, 23), box(20, 40, 28, 43)
    ends = {"deep_mm": 40.0, "share": 0.75}
    assert between_two_walls((28, 40, 50, 43), [party_wall, wall], 35.28, **ends)
    assert not between_two_walls((28, 20, 50, 23), [party_wall, stub], 35.28, **ends)


def test_a_name_from_the_flats_own_sheet_is_used_only_where_the_plan_prints_none():
    walls, door, outer = _floor()
    rows = rooms_between_painted_walls(outer, [], walls, [door], (), mm_per_pt=MM, names=[("STUDY", 20, 60)], names_elsewhere=[("BED 1", 20, 60), ("LIVING", 150, 60)])
    assert sorted((r["display_name"], r["name_basis"]) for r in rows) == [("LIVING", "named_on_the_sheet_that_draws_this_flat"), ("STUDY", "pdf_text_inside_the_space")]
