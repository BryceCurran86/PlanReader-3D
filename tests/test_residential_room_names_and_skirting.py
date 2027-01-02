"""Rooms are sorted by the names plans really print, and a name nobody knows holds the skirting instead of dropping out of it."""
import pytest

from pb_residential_room_geometry import (
    _classify_space,
    names_the_lists_do_not_know,
    voids_with_a_hall_in_them,
)


@pytest.mark.parametrize("name, kind", [
    ("BEDROOM 1", "bedroom"), ("BED4", "bedroom"), ("M. BEDROOM", "bedroom"), ("BATHROOM", "wet_area"), ("LDRY", "wet_area"), ("PDR", "wc_toilet"),
    ("W.C.", "wc_toilet"), ("W.I.R", "robe_storage"), ("W.I.P", "pantry"), ("M.P.R", "living_open_plan"), ("THEATRE", "living_open_plan"),
    ("COURTYARD", "outdoor_covered"), ("PORCH", "outdoor_covered"), ("LOBBY", "circulation"), ("BED 1", "bedroom"), ("L'DRY", "wet_area"),
    ("LDRY / ENTRY / LIVING / DINING", "living_open_plan"), ("ENS 2 / WIR", "robe_storage"), ("VOID BELOW", "unresolved_enclosed_space"),
])
def test_a_room_is_sorted_by_the_name_printed_in_it(name, kind):
    got = _classify_space(name, "named_region")
    assert got == kind or (name.startswith("LDRY /") and got in ("circulation", "living_open_plan"))


def _room(name, x=0.0):
    return {"region_id": name, "display_name": name, "labels": [name], "role": "named_region",
            "polygon_pdf_pts": [[x, 0], [x + 100, 0], [x + 100, 100], [x, 100]]}


def test_a_name_nobody_knows_is_reported_and_a_lift_or_void_is_not():
    assert names_the_lists_do_not_know([_room("SNUGGERY"), _room("BED 1"), _room("LIFT"), _room("VOID")]) == ["SNUGGERY"]


def test_a_void_with_doors_into_it_holds_a_hall():
    door = lambda y: {"opening_category": "internal_door", "bounds_pdf_pts": [100, y, 103, y + 20]}
    assert voids_with_a_hall_in_them([_room("VOID BELOW")], [door(10), door(60)], 35.28) == [("VOID BELOW", 12.4)]
    assert voids_with_a_hall_in_them([_room("VOID BELOW")], [door(10)], 35.28) == []


def _rows(outer_wall, regions):
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    floors = [{"region_id": r["region_id"], "display_name": r["display_name"], "finished_installation_area_m2": 10.0} for r in regions]
    out = build_takeoff_schedule({"measurements": {"mm_per_pt": 35.28, "floor_measurements": floors}, "skirting": {"total_net_skirting_lm": 20.0}},
                                 regions=regions, outer_wall=outer_wall)
    return {r["key"]: r for r in out["rows"]}


def test_skirting_is_held_wherever_the_floor_it_runs_round_is_held():
    apart = [_room("BED 1"), _room("BED 2", 200)]
    assert _rows(None, apart)["skirting"]["status"] == "Measured"
    assert _rows({"status": "ABSTAINED"}, apart)["skirting"]["status"] == "Needs review"
    assert _rows(None, [_room("BED 1"), _room("BED 2", 50)])["skirting"]["status"] == "Needs review"


def test_a_wet_room_read_with_a_dry_one_is_found():
    from pb_residential_room_geometry import wet_rooms_read_with_a_dry_one
    names = ["M.BED / ENS", "LIVING / KIT / LDRY", "BATH / WC", "BED 1", "DINING / LIVING", "LDRY CPD"]
    assert wet_rooms_read_with_a_dry_one([{"display_name": n} for n in names]) == ["M.BED / ENS", "LIVING / KIT / LDRY"]


def test_a_laundry_chute_is_no_laundry():
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE as names
    assert not names.search("-LAUNDRY CHUTE") and names.findall("LAUNDRY / CHUTE ROOM") == ["LAUNDRY"] and names.search("LAUND")
