"""A beam drawn over the floor is not two passages, and a stair only part read holds the upper floor's total."""
from pb_residential_stair_wells import opening_only_part_read
from pb_residential_takeoff_schedule import build_takeoff_schedule
from pb_residential_wall_gap_openings import _drop_beams_drawn_across_the_floor

MM = 35.277778


def passage(lo, hi, x=404.3, kind="open"):
    return {"axis": "vertical", "bounds_pdf_pts": [x, lo, x + 4.3, hi], "gap_width_mm": (hi - lo) * MM, "gap_kind": kind}


def left(*rows):
    found = dict(enumerate(rows))
    _drop_beams_drawn_across_the_floor(found, MM)
    return sorted(found)


def test_a_frame_across_two_bays_is_not_two_passages():
    assert left(passage(298, 409), passage(410.4, 521.4)) == []


def test_two_garage_doors_with_a_pier_between_them_stay():
    assert left(passage(298, 383), passage(391.5, 476.5)) == [0, 1]


def test_doorways_glass_and_a_passage_on_its_own_stay():
    assert left(passage(298, 409)) == [0]
    assert left(passage(298, 323), passage(324, 349)) == [0, 1]
    assert left(passage(298, 409, kind="glazed"), passage(410.4, 521.4)) == [0, 1]
    assert left(passage(298, 409), passage(410.4, 521.4, x=420.0)) == [0, 1]


FLOOR = {"measurements": {"floor_measurements": [{"display_name": "LANDING", "finished_installation_area_m2": 15.6}],
                          "floor_totals_by_finish_m2": {"timber": 15.6}}}
PART = {"tread_lines": [5], "directions": [], "area_m2": 1.0, "bbox_pdf_pts": [0, 0, 10, 10]}


def floor(stairs, **kw):
    rows = {r["key"]: r for r in build_takeoff_schedule(FLOOR, stairs=stairs, **kw)["rows"]}
    return rows["floor"], rows["floor.timber"]


def test_an_upper_floor_with_a_stair_only_part_read_is_held():
    for r in floor([PART], stands_on_a_storey=True):
        assert r["status"] == "Needs review" and "stair" in r["note"]


def test_the_ground_floor_and_a_stair_read_whole_are_not_held():
    assert all(r["status"] == "Measured" for r in floor([PART]))
    assert all(r["status"] == "Measured" for r in floor([{**PART, "tread_lines": [8, 6]}], stands_on_a_storey=True))
    assert not opening_only_part_read([{**PART, "directions": ["DN"]}])
