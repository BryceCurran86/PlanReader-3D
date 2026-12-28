from shapely.geometry import box

from pb_residential_complete_trades import floors_between_storeys
from pb_residential_storey_footprints import basement_past_the_floor_above_m2
from pb_residential_takeoff_schedule import build_takeoff_schedule, upper_slab_to_price
from pb_residential_upper_slabs import printed_upper_slab_thickness, slab_of_this_floor, upper_slab_thickness_entered

OUTER = {"status": "CANDIDATE", "footprint_area_m2": 400.0, "outer_ring_pdf_pts": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]}
MM = 20.0


def _rows(said, *, storeys, below=True, outer=OUTER, regions=(), stairs=(), from_below=(), **kw):
    own = slab_of_this_floor(outer, regions, stairs, MM, stairs_from_below=from_below)
    takeoff = {"complete_trades": {"slab_and_siteworks": {"floors_between_storeys": said, "upper_slab": own}}}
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


def _room(name, x0, y0, x1, y1, role="named_region"):
    return {"region_id": name, "display_name": name, "role": role, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def test_openings_come_out_of_the_slab_and_a_lobby_does_not():
    rooms = [_room("LIFT", 0, 0, 100, 100), _room("LIFT LOBBY", 100, 0, 300, 100), _room("FIRE STAIR", 300, 0, 400, 200), _room("LIVING / STAIR", 400, 0, 900, 400)]
    own = slab_of_this_floor(OUTER, rooms, (), MM)
    assert own["openings_m2"] == 12.0 and own["net_m2"] == 388.0
    row = _rows({"concrete_page": 4}, storeys=4, regions=rooms)["slab_between"]
    assert row["quantity"] == 388.0 and "12.0 m² of openings taken out" in row["note"]


def test_a_stair_that_comes_up_from_below_is_an_opening_and_one_that_only_goes_up_is_not():
    stair = {"bbox_pdf_pts": [0, 0, 100, 100], "directions": [], "tread_lines": [9], "floor_is_open": False}
    assert slab_of_this_floor(OUTER, (), [stair], MM)["openings_m2"] == 0.0
    assert slab_of_this_floor(OUTER, (), [stair], MM, stairs_from_below=[0])["openings_m2"] == 4.0


def test_a_shaft_named_only_by_its_mark():
    space = _room("Unlabelled", 0, 0, 100, 100, role="unclassified_enclosed_region")
    assert slab_of_this_floor(OUTER, [space], (), MM, words=[(40, 40, 60, 60, "LIFT")])["openings_m2"] == 4.0
    assert slab_of_this_floor(OUTER, [space], (), MM, words=[(40, 40, 60, 60, "STORE")])["openings_m2"] == 0.0


def test_balconies_are_a_line_of_their_own():
    rows = _rows({"concrete_page": 4}, storeys=4, regions=[_room("BALCONY", 1000, 0, 1100, 200), _room("BALCONY", 0, 0, 100, 100)])
    assert rows["slab_balcony"]["quantity"] == 8.0 and rows["slab_between"]["quantity"] == 400.0      # the one inside the walls is in the floor slab
    assert rows["slab_upper_edge"]["quantity"] == 84.0


def test_volume_and_mesh_only_with_a_thickness():
    assert "slab_upper_volume" not in _rows({"concrete_page": 4}, storeys=4)
    with upper_slab_thickness_entered(200):
        rows = _rows({"concrete_page": 4}, storeys=4)
    assert rows["slab_upper_volume"]["quantity"] == 80.0 and "you entered" in rows["slab_upper_volume"]["note"] and rows["slab_upper_mesh"]["quantity"] == 400.0
    assert printed_upper_slab_thickness(["", "200mm THICK SUSPENDED CONCRETE SLAB"]) == (200, 2)
    assert printed_upper_slab_thickness(["200 THK SUSPENDED SLAB", "250 THK SUSPENDED SLAB"]) is None


def test_the_quote_has_the_upper_slab_unless_the_floors_are_timber():
    own = slab_of_this_floor(OUTER, [_room("BALCONY", 1000, 0, 1100, 200)], (), MM)
    price = lambda said, **kw: upper_slab_to_price({"floors_between_storeys": said, "upper_slab": own}, **{"stands_on_a_storey": True, "storeys": 4, **kw})
    assert price({"concrete_page": 1}) == price({}) == 408.0
    assert price({"timber_page": 1}) is None and price({}, storeys=2) is None and price({}, stands_on_a_storey=False) is None


def test_a_plan_drawn_for_three_levels_prices_three_slabs():
    from pb_residential_roof_exterior_costing import compute_live_trade_costing, cost_for_levels
    cost = compute_live_trade_costing({}, complete_trades={"slab_and_siteworks": {"total_slab_area_m2": 100.0, "upper_slab_to_price_m2": 50.0}})
    lines = {ln["rate_key"]: ln["quantity"] for ln in cost_for_levels(cost, [1, 2, 3])["lines"]}
    assert lines == {"slab_concrete_area": 100.0, "suspended_slab_area": 150.0}
