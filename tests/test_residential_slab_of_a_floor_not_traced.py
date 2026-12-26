"""The slab of the lowest floor stays on the list, held, when that floor's outside wall did not close."""
from pb_residential_takeoff_schedule import build_takeoff_schedule


def slab(status, on_ground, area=None):
    takeoff = {"complete_trades": {"slab_and_siteworks": {"total_slab_area_m2": area}}}
    out = build_takeoff_schedule(takeoff, outer_wall={"status": status}, stands_on_the_ground=on_ground)
    return next((r for r in out["rows"] if r["key"] == "slab"), None)


def test_the_lowest_floor_keeps_a_held_slab_line():
    row = slab("ABSTAINED", True)
    assert (row["quantity"], row["status"]) == (None, "Needs review")
    assert "did not close" in row["note"]


def test_a_floor_standing_on_another_has_no_slab():
    assert slab("ABSTAINED", False) is None


def test_a_slab_that_was_measured_is_left_alone():
    assert slab("CANDIDATE", True, 120.0)["quantity"] == 120.0
