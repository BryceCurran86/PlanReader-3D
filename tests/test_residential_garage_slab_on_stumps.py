"""A floor on stumps needs no slab, and a garage slab the plans name is counted on its own."""
import fitz
from shapely.geometry import box

from pb_residential_complete_trades import extract_and_measure_slab_and_siteworks
from pb_residential_storey_footprints import garage_to_the_outside
from pb_residential_takeoff_schedule import build_takeoff_schedule

GARAGE = {"area_m2": 36.0, "edge_m": 24.0}


def plans(tmp_path, *notes):
    doc, path = fitz.open(), tmp_path / "set.pdf"
    page = doc.new_page()
    for k, note in enumerate(notes):
        page.insert_text((50, 100 + 40 * k), note)
    doc.save(path)
    return path


def slab(path, **kw):
    return extract_and_measure_slab_and_siteworks(path, **{"building_envelope_plan_m2": None, "exterior_perimeter_m": None, **kw})


def test_only_a_named_garage_slab_is_counted_on_a_floor_over_stumps(tmp_path):
    named = plans(tmp_path, "STUMP AND FOOTINGS", "GARAGE 100mm CONCRETE RAFT SLAB")
    got = slab(named, garage=GARAGE)
    assert (got["total_slab_area_m2"], got["slab_edge_perimeter_lm"], got["garage_slab_only"]) == (36.0, 24.0, True)
    assert slab(named)["total_slab_area_m2"] is None
    assert slab(named, building_envelope_plan_m2=50.0, garage=GARAGE)["total_slab_area_m2"] == 50.0


def test_a_clause_about_tree_stumps_or_no_named_slab_gives_nothing(tmp_path):
    assert slab(plans(tmp_path, "REMOVE ALL STUMPS & ROOTS", "GARAGE SLAB"), garage=GARAGE)["total_slab_area_m2"] is None
    assert slab(plans(tmp_path, "STUMPS AND FOOTINGS", "GARAGE"), garage=GARAGE)["total_slab_area_m2"] is None


def test_the_garage_is_taken_to_the_outside_of_its_walls():
    rooms = [{"display_name": "GARAGE", "polygon_pdf_pts": [[10, 10], [70, 10], [70, 70], [10, 70]]},
             {"display_name": "HALL", "polygon_pdf_pts": [[72, 10], [98, 10], [98, 70], [72, 70]]}]
    got = garage_to_the_outside(box(7, 7, 101, 73), rooms, 100.0)
    assert abs(got["area_m2"] - 6.5 * 6.5) < 0.2 and abs(got["edge_m"] - 26.0) < 0.3
    assert garage_to_the_outside(box(7, 7, 101, 73), rooms[1:], 100.0) is None


def test_the_lower_slab_is_settled_where_the_floor_above_stands_on_stumps():
    def lower(stumps):
        t = {"measurements": {}, "complete_trades": {"slab_and_siteworks": {"total_slab_area_m2": 46.6, "stands_on_stumps": stumps, "garage_slab_printed": True}}}
        return next(r for r in build_takeoff_schedule(t, floor_above_past_m2=180.0)["rows"] if r["key"] == "slab")
    assert lower(False)["status"] == "Needs review"
    assert lower(True)["status"] != "Needs review" and "garage slab" in lower(True)["note"]
