from shapely.geometry import box

from pb_residential_complete_trades import floors_between_storeys
from pb_residential_storey_footprints import basement_past_the_floor_above_m2
from pb_residential_takeoff_schedule import build_takeoff_schedule

OUTER = {"status": "CANDIDATE", "footprint_area_m2": 400.0}


def _rows(said, *, storeys, below=True, outer=OUTER, **kw):
    takeoff = {"complete_trades": {"slab_and_siteworks": {"floors_between_storeys": said}}}
    out = build_takeoff_schedule(takeoff, outer_wall=outer, stands_on_a_storey=below, storeys_in_building=storeys, **kw)
    return {r["key"]: r for r in out["rows"]}


def test_an_apartment_floor_lists_the_slab_it_stands_on():
    row = _rows({"concrete_page": 4}, storeys=5)["slab_between"]
    assert (row["quantity"], row["status"]) == (400.0, "Measured") and "page 4" in row["note"]


def test_a_tall_building_that_does_not_say_what_its_floors_are_is_held_with_the_area():
    row = _rows({}, storeys=3)["slab_between"]
    assert (row["quantity"], row["status"]) == (400.0, "Needs review")
    assert _rows({"concrete_page": 4, "timber_page": 9}, storeys=6)["slab_between"]["status"] == "Needs review"


def test_a_two_storey_house_gets_no_slab_nobody_drew():
    assert "slab_between" not in _rows({}, storeys=2)
    assert "slab_between" not in _rows({"concrete_page": 2, "timber_page": 3}, storeys=2)
    assert "slab_between" in _rows({"concrete_page": 2}, storeys=2)


def test_the_lowest_floor_and_an_open_outline():
    assert "slab_between" not in _rows({"concrete_page": 1}, storeys=5, below=False)
    row = _rows({"concrete_page": 1}, storeys=5, outer={"status": "ABSTAINED"})["slab_between"]
    assert row["quantity"] is None and row["status"] == "Needs review"


def test_what_the_plans_say():
    assert floors_between_storeys(["SLAB ON GROUND", "125mm SUSPENDED SLAB TO ENG."]) == {"concrete_page": 2}
    assert floors_between_storeys(["CONCRETE SLAB TO ENGINEER'S DETAIL"]) == {}
    assert floors_between_storeys(["190x45 FLOOR JOISTS"]) == {"timber_page": 1}


def test_a_basement_past_the_ground_floor_has_a_slab_over_it():
    storey = {"under_ground": True, "outline_above": box(0, 0, 800, 1000)}
    assert basement_past_the_floor_above_m2(box(0, 0, 1000, 1000), storey, 20.0) == 80.0
    assert basement_past_the_floor_above_m2(box(0, 0, 1000, 1000), {**storey, "under_ground": False}, 20.0) == 0.0
    assert _rows({}, storeys=4, below=False, basement_past_the_floor_above_m2=80.0)["slab_over_basement"]["status"] == "Needs review"


def test_an_overhang_is_counted_in_one_slab_only():
    def note(said, storeys):
        slab = {"total_slab_area_m2": 200.0, "floors_between_storeys": said}
        rows = build_takeoff_schedule({"complete_trades": {"slab_and_siteworks": slab}}, stands_on_the_ground=True, floor_above_past_m2=27.0,
                                      storeys_in_building=storeys)["rows"]
        return next(r["note"] for r in rows if r["key"] == "slab")
    assert "in the slab listed on the floor above" in note({"concrete_page": 4}, 2)
    assert "needs a slab that is not counted here" in note({}, 2)
