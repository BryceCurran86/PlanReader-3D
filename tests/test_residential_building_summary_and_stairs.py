from pb_residential_electrical_counts import listed_once_for_the_building
from pb_residential_roof_exterior_costing import compute_live_trade_costing
from pb_residential_stair_takeoff import stairs_on_this_floor
from pb_residential_storey_footprints import mark_shared_stairs
from pb_residential_takeoff_schedule import build_takeoff_schedule, building_summary, summary_csv


def _well(box, directions, treads, going=250):
    return {"bbox_pdf_pts": box, "directions": directions, "tread_lines": treads, "going_mm": going, "floor_is_open": "DN" in directions}


def _floor(i, wells):
    return {"page_index": i, "status": "CANDIDATE", "mm_per_pt": 20.0, "stair_wells": wells}


def _stack(*n):
    return {i: {"level": i, "shift_to_lowest_pts": (0, 0), "storey_below": i > 0, "storey_above": i + 1 < len(n)} for i in n}


def test_a_stair_drawn_on_two_floors_is_listed_on_the_upper_one():
    low, high = [_well([0, 0, 50, 100], ["UP"], [8])], [_well([60, 0, 110, 100], ["DN"], [8, 7])]
    storeys = _stack(0, 1)
    mark_shared_stairs([_floor(0, low), _floor(1, high)], storeys)
    assert stairs_on_this_floor(low, storey=storeys[0]) is None
    got = stairs_on_this_floor(high, storey=storeys[1])
    assert (got["risers"], got["treads"]) == (15, 13) and storeys[1]["stairs_from_below"] == [0]


def test_a_middle_floor_keeps_the_flights_that_climb_it():
    same = [_well([0, 0, 100, 100], [], [9, 9])]
    storeys = _stack(0, 1, 2)
    mark_shared_stairs([_floor(i, same) for i in range(3)], storeys)
    assert [bool(stairs_on_this_floor(same, storey=storeys[i])) for i in range(3)] == [False, True, True]


def test_printed_risers_win_and_a_short_flight_is_said():
    stair, front_steps = _well([0, 0, 100, 100], ["DN"], [8, 5]), _well([900, 0, 960, 60], [], [6])
    said = [(10, 10, 40, 20, "16R(187", 1, 0, 0), (41, 10, 50, 20, "mm)", 1, 0, 1), (10, 22, 40, 32, "15G(240", 1, 1, 0), (41, 22, 50, 32, "mm)", 1, 1, 1)]
    got = stairs_on_this_floor([stair], said, 20.0)
    assert (got["risers"], got["treads"], got["going_mm"], got["riser_mm"], got["printed"]) == (16, 15, [240], [187], True)
    both = stairs_on_this_floor([stair, front_steps], said, 20.0)          # the size printed on one stair says nothing about the other
    assert (both["risers"], both["treads"], both["printed"], both["printed_on"]) == (22, 20, False, 1)
    two = stairs_on_this_floor([stair], [(10, 10, 40, 20, "5R @ 180", 1, 0, 0), (10, 30, 40, 40, "11R @ 177", 1, 1, 0)], 20.0)
    assert (two["risers"], two["treads"]) == (16, 14)
    rows = {r["key"]: r for r in build_takeoff_schedule({"stairs": got})["rows"]}
    assert rows["stair_risers"]["status"] == "Measured" and rows["stair_risers"]["section"] == "Stairs"
    few = {r["key"]: r for r in build_takeoff_schedule({"stairs": stairs_on_this_floor([_well([0, 0, 1, 1], ["UP"], [5])])})["rows"]}
    assert few["stair_risers"]["status"] == "Estimate" and "Fewer than climb a storey" in few["stair_risers"]["note"]
    assert stairs_on_this_floor([]) is None


def _wired(i, count, sheets):
    trades = {"electrical_and_plumbing": {"electrical": {"total_fixture_count": count, "counts_by_type": {"downlight": count}, "source_pages": sheets}}}
    nine = {"complete_trades": trades, "schedule": build_takeoff_schedule({"complete_trades": trades}), "trade_ledger": [{"trade": "16_electrical_fixtures", "primary_quantity": count}],
            "live_trade_costing": compute_live_trade_costing({}, complete_trades=trades)}
    return {"page_index": i, "residential_review": {"unified_nine_trade_takeoff": nine}}


def test_a_count_for_the_whole_set_is_listed_and_priced_once():
    a, b, c = _wired(2, 20, [9]), _wired(3, 20, [9]), _wired(4, 7, [10])
    assert listed_once_for_the_building([a, b, c]) == [3]
    nine = [p["residential_review"]["unified_nine_trade_takeoff"] for p in (a, b, c)]
    quantity = [next((r["quantity"] for r in n["schedule"]["rows"] if r["key"] == "electrical"), None) for n in nine]
    assert quantity == [20.0, None, 7.0]
    assert [n["live_trade_costing"]["subtotal_ex_gst"] for n in nine] == [2900.0, 0.0, 1015.0]
    assert nine[1]["trade_ledger"][0]["primary_quantity"] is None and nine[1]["schedule"]["all_checks_passed"]


def _row(key, section, quantity, status="Measured"):
    return {"key": key, "section": section, "item": key, "quantity": quantity, "unit": "m²", "status": status, "kind": "total", "of": "", "note": "", "trades": []}


def test_every_total_by_storey_and_for_the_building():
    ground = {"rows": [_row("floor", "Floors", 100.0), _row("skirting", "Skirting, architraves and cornice", 50.0), _row("slab", "Slab", 110.0)]}
    typical = {"rows": [_row("floor", "Floors", 80.0), _row("skirting", "Skirting, architraves and cornice", None, "Needs review"), _row("roof", "Roof", 90.0),
                        _row("slab_between", "Slab", 85.0)], "levels_on_this_plan": [1, 2]}
    got = {r["Item"]: r for r in building_summary([ground, typical], ["Floor plan", "Floor plan"])}
    assert got["floor"]["Whole building"] == 260.0 and got["floor"]["Floor plan (1)"] == 100.0 and got["floor"]["Floor plan (2)"] == 80.0
    assert got["skirting"]["Whole building"] is None and got["skirting"]["Status"] == "Needs review"
    assert (got["roof"]["Whole building"], got["slab"]["Whole building"], got["slab_between"]["Whole building"]) == (90.0, 110.0, 170.0)
    assert summary_csv(list(got.values())).splitlines()[0].startswith("Section,Item,Unit,Floor plan (1)")


def _level(text, x, y):
    return [(x, y, x + 20, y + 6, "FFL", 90, int(x), 0), (x, y + 7, x + 20, y + 13, text, 91, int(x), 0)]


def _two_floors_side_by_side(upper):
    stairs = [{"bbox_pdf_pts": [x, 200, x + 120, 228], "tread_lines": [18], "going_mm": 250} for x in (240, 800)]
    stairs += [{"bbox_pdf_pts": [350, 400, 379, 428], "tread_lines": [5], "going_mm": 250}, {"bbox_pdf_pts": [910, 440, 939, 476], "tread_lines": [6], "going_mm": 250}]
    return stairs, _level("+15,800", 260, 300) + _level(upper, 820, 300)


def test_a_stair_drawn_on_both_floors_of_one_sheet_is_counted_once():
    from pb_residential_stair_takeoff import stairs_on_this_floor
    stairs, words = _two_floors_side_by_side("+18,545")
    found = stairs_on_this_floor(stairs, words, 35.28)
    assert (found["stairs"], found["risers"], found["drawn_on_two_floors"]) == (2, 24, 2)


def test_two_homes_with_the_same_stair_at_one_level_keep_both():
    from pb_residential_stair_takeoff import stairs_on_this_floor
    stairs, words = _two_floors_side_by_side("+15,800")
    assert stairs_on_this_floor(stairs, words, 35.28)["stairs"] == 4
    assert stairs_on_this_floor(stairs, [], 35.28)["stairs"] == 4
