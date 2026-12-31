"""An outside wall with no ceiling height on the plans runs from one floor's printed level to the next one's."""
from pb_residential_materials_measurements import compute_independent_residential_measurements
from pb_residential_takeoff_schedule import build_takeoff_schedule

ROOM = {"region_id": "r1", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (100, 0), (100, 80), (0, 80)]}
OUTER = {"status": "CANDIDATE", "perimeter_m": 36.0, "outer_ring_pdf_pts": ROOM["polygon_pdf_pts"]}


def measured(**how):
    return compute_independent_residential_measurements([ROOM], [], mm_per_pt=100.0, exterior_wall_envelope=OUTER, **how)


def outer_row(m):
    rows = build_takeoff_schedule({"measurements": m, "openings": []}, regions=[ROOM], outer_wall=OUTER)["rows"]
    return next(r for r in rows if r["key"] == "outer_wall")


def test_the_rise_stands_in_for_the_height_as_an_estimate_and_says_so():
    m = measured(wall_height_mm=None, floor_to_floor_mm=3300.0)
    assert m["wall_measurements"]["external_wall_gross_area_m2"] == 118.8
    assert m["wall_measurements"]["total_net_wall_area_m2"] is None, "inside walls stop at a ceiling nobody printed"
    row = outer_row(m)
    assert (row["quantity"], row["status"]) == (118.8, "Estimate") and "3,300 mm" in row["note"]


def test_a_printed_ceiling_height_wins():
    m = measured(wall_height_mm=2700.0, floor_to_floor_mm=3300.0)
    assert m["wall_measurements"]["external_wall_gross_area_m2"] == 97.2 and "external_wall_floor_to_floor_mm" not in m["wall_measurements"]


def test_neither_leaves_the_wall_held():
    row = outer_row(measured(wall_height_mm=None))
    assert row["quantity"] is None and row["status"] == "Needs review"


def test_a_basement_wall_has_no_cladding_or_scaffold():
    m = measured(wall_height_mm=None, floor_to_floor_mm=3300.0)
    rows = {under: {r["key"]: r for r in build_takeoff_schedule({"measurements": m, "openings": []}, regions=[ROOM], outer_wall=OUTER, stands_on_a_storey=True, under_ground=under)["rows"]}
            for under in (False, True)}
    assert "scaffold" in rows[False] and "Cladding" in rows[False]["outer_wall"]["trades"]
    assert "scaffold" not in rows[True] and "Cladding" not in rows[True]["outer_wall"]["trades"]
    assert "Below ground: choose" in rows[True]["outer_wall"]["note"] and "Finish:" not in rows[True]["outer_wall"]["note"]
    assert rows[True]["outer_wall"]["quantity"] == rows[False]["outer_wall"]["quantity"]
