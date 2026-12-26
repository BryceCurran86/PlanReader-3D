"""Stud spacing printed for each kind of wall, bulkheads marked on the plan and niches labelled on it reach the take-off."""
import fitz

from pb_residential_complete_trades import extract_and_measure_bracing_and_steel
from pb_residential_takeoff_schedule import build_takeoff_schedule, niches_on_the_plan
from pb_unified_building_takeoff import extract_framing_specs_from_sheets


def _sheet(tmp_path, *lines):
    doc, path = fitz.open(), tmp_path / "notes.pdf"
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((40, 40 + 14 * i), line)
    doc.save(path)
    doc.close()
    return path


NOTES = ("1. EXTERNAL STUD WALLS (IN CLAD WALLS) 90mm", "THICKNESS U.N.O. @ 450 MAX. CRS", "2. INTERNAL STUD WALLS 70mm THICKNESS U.N.O. @ 600mm MAX. CRS")


def _studs(path, runs):
    specs = extract_framing_specs_from_sheets(path, page_indices=[0])["stud_spacing_by_wall_mm"]
    return specs, extract_and_measure_bracing_and_steel(path, wall_frame_run_lm=60.0, wall_height_mm=2700.0, spacing_by_wall_mm=specs, run_by_wall_lm=runs)


def test_each_kind_of_wall_takes_its_own_printed_spacing(tmp_path):
    specs, steel = _studs(_sheet(tmp_path, *NOTES), {"external": 45.0, "internal": 60.0})
    assert specs == {"external": 450, "internal": 600} and steel["stud_count_by_wall"] == {"external": 100, "internal": 100}
    rows = {r["key"]: r for r in build_takeoff_schedule({"complete_trades": {"bracing_and_steel": steel}})["rows"]}
    assert rows["studs"]["quantity"] == 200 and rows["studs"]["status"] == "Estimate" and "450 mm" in rows["studs"]["note"]


def test_no_studs_are_counted_on_half_the_facts(tmp_path):
    assert _studs(_sheet(tmp_path, *NOTES), {"external": 45.0, "internal": None})[1]["estimated_stud_count"] is None
    assert _studs(_sheet(tmp_path, *NOTES[:2]), {"external": 45.0, "internal": 60.0})[0] is None
    two = _sheet(tmp_path, *NOTES, "6. EXTERNAL STUD WALLS (IN BRICK) 70mm @ 600 MAX. CRS")
    assert _studs(two, {"external": 45.0, "internal": 60.0})[0] is None


def test_niche_labels_are_counted_and_notes_are_not():
    lines = ["NICHE", "SHOWER NICHE", "NICHE TO SHOWER", "NICHE SILL HEIGHTS TO BE 1100", "04 - 06 Niche"]
    words = [(0, 0, 1, 1, w, i, 0, j) for i, line in enumerate(lines) for j, w in enumerate(line.split())]
    assert niches_on_the_plan(words) == 3 and niches_on_the_plan([(0, 0, 1, 1, "NICHE")]) == 0


def test_bulkheads_and_niches_have_their_own_rows():
    rows = {r["key"]: r for r in build_takeoff_schedule({}, bulkheads={"bulkhead_count": 7, "total_length_lm": 8.026, "printed_depth_mm": 300}, niches=2)["rows"]}
    assert rows["bulkheads"]["quantity"] == 8.026 and rows["bulkheads"]["status"] == "Estimate"
    assert rows["niches"]["quantity"] == 2 and rows["niches"]["status"] == "Needs review"
    assert not {"bulkheads", "niches"} & {r["key"] for r in build_takeoff_schedule({}, bulkheads={"status": "NO_KEY", "bulkheads": []})["rows"]}
