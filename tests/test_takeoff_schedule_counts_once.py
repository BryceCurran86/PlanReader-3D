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


@pytest.mark.parametrize("missing", [(1,), (0, 1)])
def test_missing_room_floor_area_keeps_whole_storey_and_building_totals_open(missing):
    def incomplete(t):
        floors = t["measurements"]["floor_measurements"]
        for i in missing:
            floors[i]["finished_installation_area_m2"] = None
        t["measurements"]["floor_totals_by_finish_m2"] = {} if len(missing) == 2 else {"carpet": 12.0}

    s = build(incomplete)
    floor = row(s, "floor")
    assert floor["quantity"] is None and floor["status"] == "Needs review"
    assert "not measured" in floor["note"].lower()
    total = building_totals([s])[0]
    assert total["Total (m²)"] is None and total["Status"] == "Needs review"
    assert "Floor finishes add up to the floor total" not in {c["check"] for c in s["checks"]}
    if len(missing) == 1:
        assert row(s, "floor.carpet")["quantity"] == 12.0
        assert row(s, "floor.carpet")["status"] == "Needs review"


def test_missing_area_of_a_room_already_included_in_its_parent_does_not_hold_floor_total():
    def included_unknown(t):
        t["measurements"]["floor_measurements"][2]["finished_installation_area_m2"] = None

    assert row(build(included_unknown), "floor")["quantity"] == 24.5


def test_unauthorised_candidate_rows_are_review_held_and_keep_estimate_provenance():
    def candidate(t):
        t["quantity_authorized"] = False
        t["roof_and_exterior"] = {"roof_and_drainage": {"sloped_main_roof_sheeting_area_m2": 30.0}}

    s = build(candidate)
    assert all(r["status"] == "Needs review" for r in s["rows"])
    assert row(s, "floor")["quantity"] == 24.5
    assert "not authorised" in row(s, "floor")["note"].lower()
    assert row(s, "roof")["quantity"] == 30.0
    assert "estimate" in row(s, "roof")["note"].lower()
    building_floor = building_totals([s])[0]
    assert building_floor["Status"] == "Needs review"
    assert "not authorised" in building_floor["Notes"].lower()
    assert "Needs review" in export_schedule_csv(s)
    assert row(build(), "floor")["status"] == "Measured"


def test_missing_printed_openings_leave_total_open_and_known_counts_on_review():
    shortfall = [{"kind": "window", "tags_printed": 5, "openings_read": 1}]
    s = build(tags_not_read=shortfall)
    assert row(s, "openings")["quantity"] is None
    assert row(s, "openings")["status"] == "Needs review"
    assert "5" in row(s, "openings")["note"] and "1" in row(s, "openings")["note"]
    assert row(s, "openings.window")["quantity"] == 1
    assert row(s, "openings.window")["status"] == "Needs review"
    assert "Distinct opening tag labels exceed candidates" in failed(s)
    assert "labels do not establish physical opening counts" in row(s, "openings")["note"].lower()
    assert "CHECK THIS" in export_schedule_csv(s)

    empty = build(lambda t: t.update(openings=[]), tags_not_read=shortfall)
    assert row(empty, "openings")["quantity"] is None
    assert "Distinct opening tag labels exceed candidates" in failed(empty)


@pytest.mark.parametrize("ids", [(None,), ("",), ("same", "same")])
def test_missing_or_duplicate_opening_identity_never_certifies_count(ids):
    s = build(lambda t: t.update(openings=[{"opening_id": identity, "opening_category": "window"} for identity in ids]))
    assert row(s, "openings")["quantity"] is None
    assert row(s, "openings")["status"] == "Needs review"
    assert row(s, "openings.window")["status"] == "Needs review"
    assert "No opening is listed twice" in failed(s)


@pytest.mark.parametrize("ids", [(None,), ("same", "same")])
def test_missing_or_duplicate_opening_identity_holds_dependent_wall_and_trim_rows(ids):
    def incomplete(t):
        t["openings"] = [{"opening_id": identity, "opening_category": "hinged_door",
                          "opening_area_m2": 2.0, "wall_location": "external"} for identity in ids]
        t["skirting"] = {"total_net_skirting_lm": 10.0, "total_wet_area_tile_skirting_lm": 2.0}
        t["architraves"] = {"total_architrave_lm": 5.0}
        t["framing"] = {"total_lintel_order_length_lm": 3.0}
        t["complete_trades"]["waterproofing"] = {"doorway_waterstop_angles_lm": 1.0}

    s = build(incomplete)
    for key in ("inner_wall", "inner_wall.tiled", "outer_wall", "insulation.wall",
                "skirting", "tile_skirting", "waterstop", "architrave", "lintels"):
        assert row(s, key)["status"] == "Needs review"
        assert "identities" in row(s, key)["note"].lower()


def test_unread_door_can_affect_external_wall_and_doorway_quantities():
    def sized(t):
        t["openings"] = [{"opening_id": "w1", "opening_category": "window",
                          "opening_area_m2": 2.0, "wall_location": "external"}]
        t["skirting"] = {"total_net_skirting_lm": 10.0}
        t["complete_trades"]["waterproofing"] = {"doorway_waterstop_angles_lm": 1.0}

    s = build(sized, tags_not_read=[{"kind": "door", "tags_printed": 2, "openings_read": 1}])
    for key in ("inner_wall", "outer_wall", "insulation.wall", "skirting", "waterstop"):
        assert row(s, key)["status"] == "Needs review"
        assert "plan tags" in row(s, key)["note"].lower()
    assert "estimate" in row(s, "inner_wall")["note"].lower()


def test_incomplete_openings_do_not_hide_zero_or_missing_dependent_totals():
    def incomplete(t):
        t["openings"] = []
        t["skirting"] = {"total_net_skirting_lm": 0.0, "total_wet_area_tile_skirting_lm": 0.0}
        t["framing"] = {"total_lintel_order_length_lm": 0.0}
        t["complete_trades"]["waterproofing"] = {"doorway_waterstop_angles_lm": 0.0}

    s = build(incomplete, tags_not_read=[{"kind": "door", "tags_printed": 2, "openings_read": 0}])
    for key in ("skirting", "tile_skirting", "waterstop", "architrave", "lintels"):
        assert row(s, key)["quantity"] is None
        assert row(s, key)["status"] == "Needs review"
        assert "plan tags" in row(s, key)["note"].lower()


def test_original_drawn_opening_outside_ring_holds_dependent_totals():
    drawn = [{"detector": "drawn_swing_arc", "closed_line_pdf_pts": [[240, 10], [240, 30]]}]
    s = build(lambda t: t.update(openings=[]), openings=drawn)
    assert row(s, "floor")["status"] == "Needs review"
    assert "1 door" in row(s, "floor")["note"]
    assert row(s, "outer_wall")["status"] == "Needs review"


def test_unread_indoor_room_leaves_dependent_totals_open_and_parts_review_held():
    s = build(unread_rooms=["STUDY"])
    for key in ("floor", "ceiling", "inner_wall"):
        assert row(s, key)["quantity"] is None
        assert row(s, key)["status"] == "Needs review"
        assert "STUDY" in row(s, key)["note"]
        assert "Known subtotal" in row(s, key)["note"]
    assert row(s, "floor.carpet")["quantity"] == 12.0
    assert row(s, "floor.carpet")["status"] == "Needs review"
    assert "Incomplete" in row(s, "floor.carpet")["note"]
    assert all(r["Total (m²)"] is None for r in building_totals([s])[:3])
    assert "Floor finishes add up to the floor total" not in {c["check"] for c in s["checks"]}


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
