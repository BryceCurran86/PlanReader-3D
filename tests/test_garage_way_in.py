"""The one opening a car fits through in a garage's outside wall is its garage door, unless it is tagged as a window."""
from pb_residential_opening_rules import _the_way_in_to_a_garage


def found(*rows):
    rows = [dict(opening_category=c, label=label, width_mm=w, adjacent_room_names=names, adjacent_room_ids=names) for c, label, w, names in rows]
    _the_way_in_to_a_garage(rows)
    return [r["opening_category"] for r in rows]


G = ["DOUBLE GARAGE"]


def test_the_only_wide_opening_is_the_garage_door():
    assert found(("window", None, 5200, G)) == ["garage_door"]
    assert found(("door", "D04", 3000, G), ("window", "W03", 2700, G)) == ["garage_door", "window"]
    assert found(("window", None, 2730, G), ("window", None, 3590, G)) == ["garage_door", "garage_door"]


def test_a_window_stays_a_window():
    assert found(("window", "GW07", 2712, G), ("window", None, 1800, G)) == ["window", "window"]
    assert found(("garage_door", None, 2700, G), ("window", None, 2700, G)) == ["garage_door", "window"]
    assert found(("window", None, 5200, ["GARAGE", "STORE"]), ("window", None, 5200, ["LIVING"])) == ["window", "window"]


def test_an_opening_read_without_a_width_is_measured_as_drawn():
    row = {"opening_category": "window", "label": None, "bounds_pdf_pts": [388, 457, 390, 534], "adjacent_room_names": G, "adjacent_room_ids": G}
    _the_way_in_to_a_garage([row], 35.278)
    assert row["opening_category"] == "garage_door"
