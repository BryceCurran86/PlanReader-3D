"""The organised take-off: each surface once, parts that add up, and nothing missing without a word."""
import copy

import pytest

from pb_residential_takeoff_schedule import (
    build_takeoff_schedule, building_totals, display_rows, export_schedule_csv, schedule_problems, trade_rows)

SQ = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
REGIONS = [{"region_id": "a", "display_name": "BED 1", "polygon_pdf_pts": SQ(0, 0, 100, 100)},
           {"region_id": "b", "display_name": "BATH", "polygon_pdf_pts": SQ(103, 0, 203, 100)}]
OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": SQ(-3, -3, 206, 103)}
TAKEOFF = {
    "measurements": {
        "mm_per_pt": 35.0,
        "floor_measurements": [{"region_id": "a", "finished_installation_area_m2": 12.0}, {"region_id": "b", "finished_installation_area_m2": 12.5},
                               {"region_id": "robe", "finished_installation_area_m2": 1.0, "included_in_parent_figured_region_id": "a"}],
        "floor_totals_by_finish_m2": {"carpet": 12.0, "tiles": 12.5},
        "ceiling_measurements": [{"region_id": "a", "display_name": "BED 1", "ceiling_profile": "flat", "measured_ceiling_area_m2": 12.0},
                                 {"region_id": "b", "display_name": "BATH", "ceiling_profile": "raked", "measured_ceiling_area_m2": 13.0}],
        "known_ceiling_projection_subtotal_m2": 25.0,
        "wall_measurements": {"total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 10.0, "total_net_wall_area_m2": 70.0,
                              "internal_dry_plasterboard_net_m2": 40.0, "internal_wet_area_net_m2": 30.0, "internal_garage_net_m2": 0.0,
                              "exterior_perimeter_m": 22.0, "exterior_perimeter_basis": "outer_ring", "external_wall_gross_area_m2": 60.0,
                              "external_wall_opening_deduction_m2": 8.0, "external_wall_net_area_m2": 52.0,
                              "rooms": [{"net_wall_area_m2": 40.0}, {"net_wall_area_m2": 30.0}]}},
    "openings": [{"opening_id": "w1", "opening_category": "window"}, {"opening_id": "d1", "opening_category": "hinged_door"}],
    "complete_trades": {"wall_tiling_and_painting_split": {"internal_wall_tiling_m2": 20.0, "total_internal_wall_painting_m2": 50.0},
                        "roof_details_and_insulation": {"insulation": {"external_wall_batts_area_m2": 52.0}}},
}


def build(change=lambda t: None, **kw):
    t = copy.deepcopy(TAKEOFF)
    change(t)
    return build_takeoff_schedule(t, **{"regions": REGIONS, "outer_wall": OUTER, **kw})


def row(s, key):
    return next(r for r in s["rows"] if r["key"] == key)


def failed(s):
    return [c["check"] for c in s["checks"] if not c["passed"]]


def test_every_total_is_its_parts_and_a_surface_is_counted_once():
    s = build()
    assert s["all_checks_passed"] and failed(s) == []
    assert row(s, "floor")["quantity"] == 24.5                         # the robe inside BED 1 is not added again
    assert [b["Total (m²)"] for b in building_totals([s, s])] == [49.0, 50.0, 140.0, 104.0]
    assert row(s, "insulation.wall")["kind"] == "same" and row(s, "inner_wall.tiled")["kind"] == "same"


def test_one_trade_never_gets_a_total_and_its_parts():
    s = build()
    assert schedule_problems(s["rows"]) == []
    painting = {r["key"]: r["quantity"] for r in trade_rows(s, "Painting")}
    assert painting == {"ceiling": 25.0, "inner_wall.painted": 50.0, "outer_wall": 52.0}
    twice = [*s["rows"], dict(row(s, "floor.tiles"), key="again")]
    assert any("listed twice" in p for p in schedule_problems(twice))
    both = [dict(r, trades=["Tiling"]) if r["key"] == "floor" else r for r in s["rows"]]
    assert any("total it is part of" in p for p in schedule_problems(both))


def test_sums_that_do_not_add_up_and_rooms_that_overlap_are_reported():
    def bad(t):
        t["measurements"]["wall_measurements"]["internal_wet_area_net_m2"] = 25.0
    assert "Dry, wet and garage walls add up to the net area" in failed(build(bad))
    lapped = [REGIONS[0], dict(REGIONS[1], polygon_pdf_pts=SQ(90, 0, 203, 100))]
    assert "No two rooms cover the same floor" in failed(build(regions=lapped))


def test_floor_in_no_room_is_listed_and_the_totals_are_held_for_review():
    s = build(outer_wall=dict(OUTER, outer_ring_pdf_pts=SQ(-3, -3, 260, 103)))
    assert row(s, "floor_left")["quantity"] > 5.0 and row(s, "floor_left")["status"] == "Needs review"
    assert row(s, "floor")["status"] == "Needs review" and "short" in row(s, "floor")["note"]
    assert "Rooms fill the space inside the outer wall" in failed(s)


def test_a_figure_that_could_not_be_read_is_shown_open_and_never_as_zero():
    def no_height(t):
        w = t["measurements"]["wall_measurements"]
        for k in list(w):
            if k.endswith("_m2"):
                w[k] = None
    s = build(no_height)
    assert row(s, "inner_wall")["quantity"] is None and row(s, "inner_wall")["status"] == "Needs review"
    assert building_totals([s])[2] == {"key": "inner_wall", "Surface": "Internal walls", "Total (m²)": None, "Status": "Needs review",
                                       "Notes": row(s, "inner_wall")["note"]}


def test_missing_area_of_a_room_already_included_in_its_parent_does_not_hold_floor_total():
    def included_unknown(t):
        t["measurements"]["floor_measurements"][2]["finished_installation_area_m2"] = None

    assert row(build(included_unknown), "floor")["quantity"] == 24.5


def test_the_csv_carries_the_rows_and_the_checks():
    text = export_schedule_csv(build())
    assert "Same surface as: Total internal wall area" in text and "No two rooms cover the same floor,OK" in text
    assert display_rows(build(), "Tiling")[0]["Item"] == "Tiles floor"


def test_a_named_room_nothing_read_is_added_from_the_space_left_inside():
    from pb_residential_room_cells import named_rooms_left_inside
    ring = {"status": "CANDIDATE", "outer_ring_pdf_pts": SQ(0, 0, 200, 100)}
    read = [{"region_id": "a", "polygon_pdf_pts": SQ(0, 0, 100, 100)}]
    box = lambda x0, y0, x1, y1: {"type": "s", "color": (0, 0, 0), "width": 0.7, "items": [("l", p, q) for p, q in zip(SQ(x0, y0, x1, y1), SQ(x0, y0, x1, y1)[1:] + SQ(x0, y0, x1, y1)[:1])]}
    lines = [box(0, 0, 200, 100)]
    got = named_rooms_left_inside(ring, read, [("LOUNGE", 150.0, 50.0)], lines, (), mm_per_pt=35.0, wall_stroke_pt=0.7)
    assert [(r["display_name"], r["area_m2"]) for r in got] == [("LOUNGE", pytest.approx(12.25, abs=0.01))]
    assert named_rooms_left_inside(ring, read, [], lines, (), mm_per_pt=35.0, wall_stroke_pt=0.7) == []
    assert named_rooms_left_inside(ring, read, [("ALFRESCO", 150.0, 50.0)], lines, (), mm_per_pt=35.0, wall_stroke_pt=0.7) == []


def test_a_part_stands_alone_when_its_total_could_not_be_measured():
    def outdoor_only(t):
        t["complete_trades"]["slab_and_siteworks"] = {"alfresco_and_porch_concrete_slab_m2": 9.0, "alfresco_porch_slab_area_m2": 9.0}
    assert schedule_problems(build(outdoor_only)["rows"]) == []


def test_a_room_with_no_floor_area_holds_the_floor_total_and_is_named():
    rooms = [{"region_id": "a", "display_name": "A", "finished_installation_area_m2": 12.0}, {"region_id": "b", "display_name": "B", "finished_installation_area_m2": None}]
    row = next(r for r in build_takeoff_schedule({"measurements": {"floor_measurements": rooms}})["rows"] if r["key"] == "floor")
    assert row["quantity"] == 12.0 and row["status"] == "Needs review" and "B" in row["note"]


def test_the_floor_total_names_the_outdoor_areas_in_it():
    def decked(t):
        t["measurements"]["floor_measurements"][1]["display_name"] = "DECK"
    assert "Includes 12.5 m² outdoors: DECK 12.5." in row(build(decked), "floor")["note"]
    assert "outdoors" not in row(build(), "floor")["note"]


def test_openings_are_not_settled_while_the_outside_wall_is_not():
    assert row(build(), "openings")["status"] == "Measured"
    s = build(lambda t: t["measurements"]["wall_measurements"].update(
        exterior_perimeter_basis="outer_wall_line_not_traced", review_outside_wall_run_m=22.0, review_outside_wall_net_area_m2=52.0))
    assert row(s, "outer_run")["status"] == "Needs review"
    assert row(s, "openings")["status"] == row(s, "openings.window")["status"] == "Needs review"


def test_a_deck_area_printed_on_the_upper_floors_own_sheet_stays_there():
    def upper(t):
        t["roof_and_exterior"] = {"roof_and_drainage": {"outdoor_covered_zones_m2": {}, "outdoor_areas_on_this_sheet_m2": {"DECK": 47.01}}}
    s = build(upper, unread_rooms=["DECK"])
    assert row(s, "outdoor_floor")["quantity"] == 47.01


def test_eaves_with_no_width_stay_on_the_list_and_are_held():
    def roof(basis, plan=None):
        def change(t):
            t["roof_and_exterior"] = {"roof_and_drainage": {"status": "PROVISIONAL_ENVELOPE_ESTIMATE", "fascia_lm": 60.8, "eave_overhang_basis": basis, "roof_plan_reading": plan}}
        return build(change)
    held = row(roof("eave_overhang_not_documented_on_sheets"), "soffit")
    assert held["quantity"] is None and held["status"] == "Needs review" and "60.8 m" in held["note"]
    # a roof plan that shows no eaves, or a floor with no roof edge, asks nothing
    for s in (roof("eave_overhang_not_documented_on_sheets", {"eave_widths_mm": []}), roof("eave_overhang_not_documented_on_sheets", {"x": 1}), build()):
        assert not [r for r in s["rows"] if r["key"] == "soffit" and r["quantity"] is None]


def test_a_roof_total_measured_without_its_eaves_says_so():
    def change(t):
        t["roof_and_exterior"] = {"roof_and_drainage": {"status": "PROVISIONAL_ENVELOPE_ESTIMATE", "sloped_main_roof_sheeting_area_m2": 131.5, "secondary_patio_roof_sheeting_area_m2": 34.5,
                                                        "eave_overhang_basis": "eave_overhang_not_documented_on_sheets"}}
    assert "No eaves width" in row(build(change), "roof")["note"]


def test_a_top_floor_with_no_roof_slope_keeps_its_roof_line():
    def roof(**k):
        def change(t):
            t["roof_and_exterior"] = {"roof_and_drainage": {"status": "ACKNOWLEDGED_PARTIAL", **k}}
        return [r for r in build(change)["rows"] if r["key"] == "roof"]
    held = roof(roof_plan_area_incl_eaves_m2=255.9, roof_outline_basis="outer_wall_line")
    assert len(held) == 1 and held[0]["quantity"] is None and held[0]["status"] == "Needs review" and "255.9 m²" in held[0]["note"]
    assert not roof(roof_plan_area_incl_eaves_m2=0.0) and not roof()                   # under another floor, or under ground
    assert len(roof(roof_plan_area_incl_eaves_m2=90.0, roof_outline_basis="storey_above_not_traced")) == 1


def test_a_plan_with_spaces_but_no_named_room_keeps_its_floor_and_ceiling_lines():
    def none_measured(t):
        t["measurements"].update(floor_measurements=[], ceiling_measurements=[], floor_totals_by_finish_m2={})
    s = build(none_measured)
    for key in ("floor", "ceiling"):
        assert row(s, key)["quantity"] is None and row(s, key)["status"] == "Needs review"
    assert not [r for r in build(none_measured, regions=[])["rows"] if r["key"] in ("floor", "ceiling")]


def test_a_pavilion_and_a_studio_are_rooms():
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE

    assert all(_OUTLINED_ROOM_RE.search(t) for t in ("PROPOSED PAVILION", "STUDIO")) and not _OUTLINED_ROOM_RE.search("STUDIOS PTY LTD")


def test_a_floor_printed_far_larger_than_what_was_read_holds_every_figure():
    from pb_residential_takeoff_schedule import floor_only_partly_read

    line = lambda text, x, y, n: [(x + 30 * i, y, x + 30 * i + 28, y + 8, w, 0, n) for i, w in enumerate(text.split())]
    corners = [{"polygon_pdf_pts": SQ(0, 0, 60, 60), "area_m2": 40.0}, {"polygon_pdf_pts": SQ(900, 500, 960, 560), "area_m2": 40.0}]
    on_plan = line("BASEMENT 1", 400, 300, 1) + line("A: 1,958.08 m2", 390, 310, 2)
    found = floor_only_partly_read(on_plan, corners, 80.0)
    assert found == {"name": "BASEMENT 1", "area_m2": 1958.08}
    assert floor_only_partly_read(line("BASEMENT 1", 1400, 300, 1) + line("A: 1,958.08 m2", 1390, 310, 2), corners, 80.0) is None      # a table beside the drawing
    assert floor_only_partly_read(on_plan, corners, 1900.0) is None                                                                    # the floor was read
    assert floor_only_partly_read(line("STORE", 400, 300, 1) + line("A: 1,958.08 m2", 390, 310, 2), corners, 80.0) is None
    s = build(partly_read=found)
    assert all(r["status"] == "Needs review" for r in s["rows"] if r["quantity"] is not None) and "BASEMENT 1" in row(s, "floor")["note"]


def test_a_count_is_held_when_the_plan_draws_doors_that_were_not_placed():
    from pb_residential_takeoff_schedule import openings_seen_but_not_placed

    arc = lambda why="no_unique_wall_gap_for_closed_leaf": {"centre_pdf_pts": [1.0, 1.0], "reason": why}
    assert openings_seen_but_not_placed({"abstained_arcs": [arc()] * 13}, 3) == 13
    assert openings_seen_but_not_placed({"abstained_arcs": [arc()], "sliding_panels_without_a_name": [{}]}, 5) == 2
    assert openings_seen_but_not_placed({"abstained_arcs": [arc()] * 2}, 22) == 0                 # two robe doors among twenty-two
    assert openings_seen_but_not_placed({"abstained_arcs": [arc("wall_gap_claimed_twice")] * 4}, 9) == 0
    assert openings_seen_but_not_placed(None, 0) == 0
    row = {r["key"]: r for r in build_takeoff_schedule(copy.deepcopy(TAKEOFF), regions=REGIONS, outer_wall=OUTER, openings_left_out=13)["rows"]}
    assert row["openings"]["status"] == "Needs review" and "13 more doors" in row["openings"]["note"]
    assert row["inner_wall"]["status"] == "Needs review" and row["floor"]["status"] == "Measured"


def test_a_store_the_size_of_a_car_park_is_not_trimmed():
    from pb_residential_takeoff_schedule import _stores_as_big_as_a_car_park

    def held(name, area):
        class Rows:
            rows = [{"key": k, "quantity": 10.0, "status": "Measured", "note": ""} for k in ("floor", "skirting", "frame.outer", "cornice.cornice", "slab")]
        _stores_as_big_as_a_car_park(Rows, [{"role": "named_region", "labels": [name], "area_m2": area}])
        return [r["key"] for r in Rows.rows if r["status"] == "Needs review"]

    assert held("STORE", 1212.0) == ["skirting", "frame.outer", "cornice.cornice"]
    assert held("STORE", 12.0) == [] and held("LIVING", 400.0) == []


def test_a_living_room_read_with_its_balcony_is_not_final():
    from pb_residential_takeoff_schedule import _indoors_read_with_outdoors

    def held(*labels):
        class Rows:
            rows = [{"key": k, "quantity": 10.0, "status": "Measured", "note": ""} for k in ("floor", "ceiling", "openings")]
        _indoors_read_with_outdoors(Rows, [{"role": "named_region", "labels": list(labels), "display_name": " / ".join(labels), "area_m2": 50.0}])
        return [r["key"] for r in Rows.rows if r["status"] == "Needs review"]

    assert held("LIVING", "BALCONY") == ["floor", "ceiling"]
    assert held("BALCONY") == [] and held("LIVING", "DINING") == [] and held("PORCH", "DECK") == []


def test_a_count_known_to_be_short_by_a_door_or_two_is_an_estimate_that_says_where():
    from pb_residential_takeoff_schedule import rooms_with_a_door_not_placed

    regions = [{"display_name": "WIL", "polygon_pdf_pts": [[0, 0], [40, 0], [40, 40], [0, 40]]}]
    audit = {"abstained_arcs": [{"centre_pdf_pts": [2.0, 2.0], "reason": "no_unique_wall_gap_for_closed_leaf"},
                                {"centre_pdf_pts": [900.0, 900.0], "reason": "no_unique_wall_gap_for_closed_leaf"}, {"centre_pdf_pts": [5.0, 5.0], "reason": "pivot_screen"}]}
    missing = rooms_with_a_door_not_placed(audit, regions, 35.0)
    assert missing == ["WIL", ""]
    row = {r["key"]: r for r in build_takeoff_schedule(copy.deepcopy(TAKEOFF), regions=REGIONS, outer_wall=OUTER, doors_not_placed=missing)["rows"]}
    assert row["openings"]["status"] == "Estimate" and "2 more doors" in row["openings"]["note"] and "(near WIL)" in row["openings"]["note"]
    before = {r["key"]: r for r in build_takeoff_schedule(copy.deepcopy(TAKEOFF), regions=REGIONS, outer_wall=OUTER)["rows"]}
    assert before["openings"]["status"] == "Measured" and row["inner_wall"]["status"] == before["inner_wall"]["status"]


def test_windows_the_sheets_own_schedule_lists_and_the_plan_reading_missed_are_said():
    from pb_residential_opening_takeoff import windows_listed_and_not_read

    read = [{"opening_category": "window"}] * 8 + [{"opening_category": "stacker"}, {"opening_category": "door"}]
    assert windows_listed_and_not_read(read, "Window Schedule UNIT 2 -U2-01 AW Grand total: 10") == (10, 1)
    assert windows_listed_and_not_read(read, "Window Schedule Door Schedule Grand total: 14") == (0, 0)          # doors may be in that total
    assert windows_listed_and_not_read(read, "Grand total: 14") == (0, 0)
    row = {r["key"]: r for r in build_takeoff_schedule(copy.deepcopy(TAKEOFF), regions=REGIONS, outer_wall=OUTER, windows_short=(10, 1))["rows"]}
    assert row["openings"]["status"] == "Estimate" and "lists 10 and 9 were read, so 1 is missing" in row["openings"]["note"]
