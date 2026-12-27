"""A line that runs round wet rooms, or covers a surface, is no surer than those rooms or that surface."""
from pb_residential_takeoff_schedule import build_takeoff_schedule

BATTS = {"complete_trades": {"roof_details_and_insulation": {"insulation": {"ceiling_batts_area_m2": 40.0, "ceiling_batts_spec": "R4.0"}},
                             "waterproofing": {"doorway_waterstop_angles_lm": 0.8}},
         "skirting": {"total_wet_area_tile_skirting_lm": 8.0}, "measurements": {"ceiling_measurements": [{"display_name": "BATH", "measured_ceiling_area_m2": 40.0}]}}


def room(name, **more):
    return {"region_id": name, "role": "named_region", "display_name": name, "area_m2": 4.0,
            "polygon_pdf_pts": [[0, 0], [10, 0], [10, 10], [0, 10]], **more}


def rows(regions, **more):
    return {r["key"]: r for r in build_takeoff_schedule(BATTS, regions=regions, **more)["rows"]}


def test_tile_skirting_waits_when_a_room_with_no_name_may_be_a_bathroom():
    got = rows([room("BATH"), room("ROOM (no name on plan)", name_basis="a_door_opens_into_it")])
    assert got["tile_skirting"]["status"] == got["waterstop"]["status"] == "Needs review"
    got = rows([room("BATH")])
    assert got["tile_skirting"]["status"] == got["waterstop"]["status"] == "Measured"


def test_batts_wait_when_the_ceiling_they_lie_on_is_short():
    assert rows([room("BATH")])["insulation.ceiling"]["status"] == "Measured"
    assert rows([room("BATH")], unread_rooms=["GARAGE"])["insulation.ceiling"]["status"] == "Needs review"
