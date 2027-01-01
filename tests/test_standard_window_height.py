"""A window the plans give no height is taken at the standard one, and everything resting on it says so."""
from pb_ordered_geometry_review_ui import openings_without_a_height, windows_at_the_standard_height
from pb_residential_heights_ceilings import STANDARD_WINDOW_HEIGHT_MM, opening_height_is_assumed
from pb_residential_takeoff_schedule import build_takeoff_schedule

WALLS = {"total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 2.7, "total_net_wall_area_m2": 77.3, "internal_dry_plasterboard_net_m2": 77.3,
         "external_wall_gross_area_m2": 40.0, "external_wall_opening_deduction_m2": 2.7, "external_wall_net_area_m2": 37.3, "exterior_perimeter_m": 20.0}


def window(source, place="external", **more):
    return {"opening_id": "w", "opening_category": "window", "wall_location": place, "opening_height_mm": 1500.0, "takeoff_width_mm": 1800.0, "opening_area_m2": 2.7,
            "height_evidence": {"height_source": source}, **more}


def rows(openings):
    takeoff = {"openings": openings, "measurements": {"wall_measurements": WALLS},
               "architraves": {"total_architrave_lm": 10.0},
               "complete_trades": {"roof_details_and_insulation": {"insulation": {"external_wall_batts_area_m2": 37.3}}}}
    return {r["key"]: r for r in build_takeoff_schedule(takeoff)["rows"]}


def test_quantities_resting_on_a_standard_window_height_are_estimates_and_say_so():
    assert STANDARD_WINDOW_HEIGHT_MM == 1500.0
    read, assumed = rows([window("elevation_frame")]), rows([window("standard_window_height")])
    for key in ("inner_wall", "outer_wall", "glass", "architrave"):
        assert read[key]["status"] == "Measured" and "standard" not in read[key]["note"]
        assert assumed[key]["status"] == "Estimate" and "standard 1,500 mm" in assumed[key]["note"]
        assert assumed[key]["quantity"] == read[key]["quantity"]
    assert assumed["reveals"]["status"] == "Estimate" and "standard 1,500 mm" in assumed["reveals"]["note"]
    assert assumed["openings"]["status"] == read["openings"]["status"]                  # the count does not rest on a height
    assert not [r["key"] for r in assumed.values() if r["key"].startswith(("insulation.", "glass.")) and r["status"] == "Measured"]


def test_a_window_between_two_rooms_leaves_the_outside_wall_measured():
    inside = rows([window("standard_window_height", "internal")])
    assert inside["inner_wall"]["status"] == "Estimate" and inside["outer_wall"]["status"] == "Measured"


def test_the_estimator_is_still_offered_a_height_of_their_own():
    page = lambda o: {"pages": [{"residential_review": {"unified_nine_trade_takeoff": {"openings": [o]}}}]}
    assumed = window("standard_window_height")
    assert opening_height_is_assumed(assumed)
    assert windows_at_the_standard_height(page(assumed)) == 1 and openings_without_a_height(page(assumed)) == {}
    for source in ("elevation_frame", "schedule_tag", "entered_by_the_estimator"):
        assert windows_at_the_standard_height(page(window(source))) == 0


def test_where_a_height_came_from_reaches_the_take_off():
    from pb_unified_building_takeoff import build_unified_nine_trade_takeoff

    room = {"region_id": "r", "role": "named_region", "display_name": "BED 1", "polygon_pdf_pts": [[0, 0], [100, 0], [100, 100], [0, 100]]}
    openings = [window(source, opening_id=source, bounds_pdf_pts=[x, 0, x + 20, 3]) for x, source in ((10, "standard_window_height"), (50, "elevation_frame"))]
    takeoff = build_unified_nine_trade_takeoff(regions=[room], openings=openings, mm_per_pt=35.0, wall_height_mm=2400.0, joinery_head_height_mm=None)
    assert {o["opening_id"]: o["height_evidence"]["height_source"] for o in takeoff["openings"]} == {k: k for k in ("standard_window_height", "elevation_frame")}
