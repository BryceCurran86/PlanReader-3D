"""Alteration plans: floor and ceiling split into rooms marked existing and the rest."""
import pytest

from pb_residential_takeoff_schedule import build_takeoff_schedule, marked_existing


@pytest.mark.parametrize("name,existing", [
    ("EX. BED 2", True), ("EX BEDROOM", True), ("EXISTING LOUNGE", True), ("EX DINING / EX KITCHEN", True), ("EX. LAUNDRY / LAUNDRY", False),
    ("EXERCISE ROOM", False), ("EXTERNAL STORE", False), ("BATH", False), ("", False), (None, False)])
def test_only_a_name_that_says_so_is_existing(name, existing):
    assert marked_existing(name) is existing


def _rows(names):
    floors = [{"display_name": n, "region_id": str(i), "finished_installation_area_m2": 10.0 + i} for i, n in enumerate(names)]
    ceilings = [{"display_name": n, "measured_ceiling_area_m2": 9.0} for n in names]
    out = build_takeoff_schedule({"measurements": {"floor_measurements": floors, "ceiling_measurements": ceilings,
                                                   "known_ceiling_projection_subtotal_m2": 9.0 * len(names),
                                                   "floor_totals_by_finish_m2": {"unspecified": sum(f["finished_installation_area_m2"] for f in floors)}}})
    assert out["all_checks_passed"]
    return {r["key"]: r for r in out["rows"]}


def test_the_two_parts_make_the_total_and_belong_to_no_trade():
    rows = _rows(["EX. BED", "EX LOUNGE", "BATH"])
    assert (rows["floor.existing"]["quantity"], rows["floor.new"]["quantity"], rows["floor"]["quantity"]) == (21.0, 12.0, 33.0)
    assert (rows["ceiling.existing"]["quantity"], rows["ceiling.new"]["quantity"]) == (18.0, 9.0)
    assert not rows["floor.existing"]["trades"] and rows["floor.existing"]["kind"] == "same"


def test_a_new_house_has_no_split():
    assert not any(k.endswith((".existing", ".new")) for k in _rows(["BED 1", "BATH"]))


def test_halls_with_no_name_go_with_the_rooms_when_every_named_one_is_existing():
    rows = _rows(["EX. BED", "EX LOUNGE", "HALL (no name on plan)"])
    assert rows["floor.existing"]["quantity"] == 33.0 and "floor.new" not in rows and "ceiling.new" not in rows
