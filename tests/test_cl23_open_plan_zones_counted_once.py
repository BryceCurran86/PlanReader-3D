"""CL23: a zone inside an open-plan room is measured with the room, and outdoor spaces are not lined inside."""
import pytest

from pb_residential_complete_trades import aggregate_multistorey_building_takeoff
from pb_residential_materials_measurements import (
    compute_independent_residential_measurements, zones_inside_their_parent,
)

MM = 10.0   # 100 pt = 1 m


def room(rid, name, x0, y0, x1, y1):
    return {"region_id": rid, "display_name": name, "labels": [name], "role": "named_region",
            "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


OPEN_PLAN = room("open", "KITCHEN / MEALS", 0, 0, 800, 500)
MEALS = room("meals", "MEALS", 400, 0, 800, 500)
BED = room("bed", "BED 1", 820, 0, 1120, 500)
ROBE = room("robe", "ROBE", 1130, 0, 1190, 500)
ALFRESCO = room("alf", "ALFRESCO", 0, 520, 400, 820)
MATCHES = {"meals": {"figured_area_m2": 20.0, "included_in_parent_region_id": "open"},
           "bed": {"figured_area_m2": 18.0, "included_subregion_ids": ["robe"]},
           "robe": {"included_in_parent_region_id": "bed"}}


def measure(regions):
    return compute_independent_residential_measurements(
        regions, [], mm_per_pt=MM, wall_height_mm=2400, page_words=[], require_explicit_ceiling_profile=False,
        figured_room_matches=MATCHES)


def test_only_a_zone_drawn_inside_its_room_is_nested():
    assert zones_inside_their_parent([OPEN_PLAN, MEALS, BED, ROBE], MATCHES) == {"meals": "open"}
    assert zones_inside_their_parent([OPEN_PLAN, MEALS], {}) == {}


def test_nested_zone_adds_nothing_to_any_total():
    alone, both = measure([OPEN_PLAN]), measure([OPEN_PLAN, MEALS])
    assert both["total_ceiling_area_m2"] == alone["total_ceiling_area_m2"] == pytest.approx(40.0)
    for key in ("total_net_wall_area_m2", "exterior_perimeter_m", "internal_wall_frame_run_lm"):
        assert both["wall_measurements"][key] == alone["wall_measurements"][key]
    assert sum(both["floor_totals_by_finish_m2"].values()) == pytest.approx(sum(alone["floor_totals_by_finish_m2"].values()))


def test_robe_beside_its_bedroom_keeps_its_own_ceiling_and_walls():
    m = measure([BED, ROBE])
    assert m["total_ceiling_area_m2"] == pytest.approx(15.0 + 3.0)
    assert {r["region_id"] for r in m["wall_measurements"]["rooms"]} == {"bed", "robe"}


def test_outdoor_space_has_no_internal_lining_but_is_listed():
    m = measure([BED, ALFRESCO])["wall_measurements"]
    assert {r["region_id"] for r in m["rooms"]} == {"bed"}
    assert m["total_net_wall_area_m2"] == pytest.approx(16.0 * 2.4)
    assert [(r["region_id"], r["reason"]) for r in m["spaces_without_internal_lining"]] == [("alf", "outdoor_space")]


def test_room_joined_to_an_outdoor_name_is_still_lined():
    m = measure([room("x", "LIVING / DECK", 0, 0, 400, 400)])["wall_measurements"]
    assert [r["region_id"] for r in m["rooms"]] == ["x"]


def test_stair_found_from_drawn_treads_reaches_the_building_summary():
    page = {"status": "CANDIDATE", "page_index": 0, "regions": [BED]}
    assert aggregate_multistorey_building_takeoff({"pages": [page]})["stairs_detected"] is False
    for wells in ([{"area_m2": 4.6}], {"wells": [{"area_m2": 4.6}]}):
        assert aggregate_multistorey_building_takeoff({"pages": [{**page, "stair_wells": wells}]})["stairs_detected"] is True


def test_room_is_placed_at_its_plan_label_not_at_a_strip_or_table_label():
    from pb_residential_ingestion_suite import _labels_standing_in_the_house as labels

    strip, table, plan = ({"name": n, "cx": x, "cy": y} for n, x, y in (
        ("PORCH", 350, 100), ("PORCH", 300, 400), ("POR'", 355, 405)))
    house = (320.0, 200.0, 900.0, 560.0)
    assert labels([strip, table, plan], "PORCH", [], house) == [plan]
    named_number = {"name": "PORCH", "cx": 400, "cy": 300}
    assert labels([named_number, plan], "PORCH", [(401, 301)], house) == [plan]
    assert labels([strip, table], "PORCH", [], house) == [] and labels([plan], "PORCH", [], None) == []


def test_a_deck_has_its_own_floor_and_ceiling_totals_and_no_insulation_or_flooring_price():
    from pb_residential_roof_exterior_costing import compute_live_trade_costing
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    house, both = measure([BED]), measure([BED, ALFRESCO])
    for total in ("total_ceiling_area_m2", "known_ceiling_projection_subtotal_m2", "floor_totals_by_finish_m2"):
        assert both[total] == house[total]
    assert sum(both["outdoor_floor_totals_by_finish_m2"].values()) > 0 and both["outdoor_ceiling_area_m2"] == pytest.approx(12.0)
    schedule = build_takeoff_schedule({"measurements": both}, regions=[BED, ALFRESCO])
    rows = {r["key"]: r for r in schedule["rows"]}
    assert "ALFRESCO" not in rows["floor"]["note"] and "ALFRESCO" in rows["outdoor_floor_read"]["note"]
    assert rows["floor"]["quantity"] == pytest.approx(sum(house["floor_totals_by_finish_m2"].values()), abs=0.001)
    assert rows["ceiling_outdoor"]["status"] == "Estimate", "an alfresco has a roof"
    deck = dict(ALFRESCO, display_name="DECK")
    held = next(r for r in build_takeoff_schedule({"measurements": measure([BED, deck])}, regions=[BED, deck])["rows"] if r["key"] == "ceiling_outdoor")
    assert held["status"] == "Needs review" and "DECK" in held["note"], "a deck may be open to the sky"
    assert rows["ceiling_outdoor"]["quantity"] == pytest.approx(12.0)
    assert not [c for c in schedule["checks"] if not c["passed"] and "add up" in c["check"]]
    priced = {ln["rate_key"]: ln["quantity"] for ln in compute_live_trade_costing({"measurements": both, "schedule": schedule})["lines"]}
    assert priced["ceilings_lined"] == pytest.approx(15.0) and priced["outdoor_ceiling_lining"] == pytest.approx(12.0)
    assert priced["flooring_standard"] == pytest.approx(sum(house["floor_totals_by_finish_m2"].values()), abs=0.001)
    shown = compute_live_trade_costing({"measurements": both, "schedule": schedule}, roof_exterior={"roof_and_drainage": {"roof_plan_reading": {"covered_lining_m2": 11.5}}})
    assert [ln["quantity"] for ln in shown["lines"] if ln["rate_key"] == "outdoor_ceiling_lining"] == [11.5]       # the same porch, once


def test_a_plan_with_only_a_deck_read_says_nothing_about_missing_rooms():
    from pb_residential_takeoff_schedule import build_takeoff_schedule
    rows = {r["key"]: r for r in build_takeoff_schedule({"measurements": measure([ALFRESCO])}, regions=[ALFRESCO])["rows"]}
    assert "outdoor_floor_read" in rows and "floor" not in rows
