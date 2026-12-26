"""Rooms with no way into any of them: the doors were missed, so skirting is not final."""
from pb_residential_takeoff_schedule import build_takeoff_schedule


def skirting(openings):
    rooms = [{"region_id": f"r{i}", "display_name": n, "role": "named_region",
              "polygon_pdf_pts": [(i * 100, 0), (i * 100 + 90, 0), (i * 100 + 90, 90), (i * 100, 90)]}
             for i, n in enumerate(("BED 1", "BED 2", "LIVING"))]
    out = build_takeoff_schedule({"skirting": {"total_net_skirting_lm": 40.0}, "openings": openings}, regions=rooms)
    return next(r for r in out["rows"] if r["key"] == "skirting")


def test_skirting_waits_when_no_door_was_read():
    row = skirting([])
    assert (row["quantity"], row["status"]) == (40.0, "Needs review")
    assert "No doors were read" in row["note"]


def test_a_door_read_settles_it():
    assert skirting([{"opening_category": "door", "opening_id": "d1"}])["status"] == "Measured"
