"""Wet areas and joinery measured from the fittings a plan draws, with an allowance only where it draws none."""
import pytest

from pb_residential_complete_trades import compute_detailed_cabinetry_measurements, compute_ncc_waterproofing_takeoff
from pb_residential_fitted_rooms import add_fitting_rows, fitted_rooms, printed_tile_size, robe_shelving, tall_units, tiles_by_room

MM = 10.0


def room(name, rid, x0, y0, x1, y1):
    return {"region_id": rid, "display_name": name, "role": "named_region", "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}


def fitting(kind, x0, y0, x1, y1, **more):
    w, h = (x1 - x0) * MM / 1000, (y1 - y0) * MM / 1000
    return {"kind": kind, "bounds_pt": (x0, y0, x1, y1), "width_m": max(w, h), "depth_m": min(w, h), "source": "drawn", "wall_side": None, **more}


BATH, ENS = room("BATH", "b", 0, 0, 300, 200), room("ENS", "e", 400, 0, 500, 300)


def test_a_shower_in_a_corner_has_two_walls_and_one_across_the_room_has_three():
    got = fitted_rooms([fitting("shower", 0, 0, 90, 120), fitting("shower", 400, 0, 500, 90)], [BATH, ENS], [], MM)
    corner, across = (r["showers"][0] for r in got["rooms"])
    assert (corner["walls_mm"], corner["screen_mm"]) == (2100, 2100)
    assert (across["walls_mm"], across["screen_mm"]) == (2800, 1000)
    wet = compute_ncc_waterproofing_takeoff([BATH, ENS], [], mm_per_pt=MM, fitted=got)
    assert wet["shower_wall_membrane_m2"] == pytest.approx(2.1 * 1.8 + 2.8 * 1.8, abs=0.01)
    assert "allowance" not in wet["shower_wall_basis"]


def test_an_allowance_stays_for_a_bathroom_whose_shower_is_not_drawn_but_not_for_a_toilet():
    toilet = room("ENSUITE TOILET", "t", 600, 0, 700, 100)
    got = fitted_rooms([fitting("shower", 0, 0, 90, 120)], [BATH, ENS, toilet], [], MM)
    wet = compute_ncc_waterproofing_takeoff([BATH, ENS, toilet], [], mm_per_pt=MM, fitted=got)
    assert {r["display_name"]: r["shower_wall_membrane_m2"] for r in wet["rooms"]} == {"BATH": 3.78, "ENS": 4.32, "ENSUITE TOILET": 0.0}
    assert "allowance" in wet["shower_wall_basis"]


def test_a_bathroom_with_a_toilet_and_neither_bath_nor_shower_read_keeps_its_allowance_and_a_small_toilet_room_does_not():
    small = room("ENS WC", "w", 600, 0, 700, 150)
    got = fitted_rooms([fitting("shower", 0, 0, 90, 120), fitting("toilet", 450, 10, 490, 80), fitting("toilet", 620, 10, 660, 80)], [BATH, ENS, small], [], MM)
    wet = compute_ncc_waterproofing_takeoff([BATH, ENS, small], [], mm_per_pt=MM, fitted=got)
    assert {r["display_name"]: r["shower_wall_membrane_m2"] for r in wet["rooms"]} == {"BATH": 3.78, "ENS": 4.32, "ENS WC": 0.0}
    assert "allowance" in wet["shower_wall_basis"]


def test_a_shower_traced_as_its_own_small_space_is_the_bathrooms_beside_it():
    stall = room("ROOM (no name on plan)", "s", 400, 310, 500, 420)
    got = fitted_rooms([fitting("shower", 400, 310, 500, 420), fitting("toilet", 450, 10, 490, 80)], [ENS, stall], [], MM)
    wet = compute_ncc_waterproofing_takeoff([ENS, stall], [], mm_per_pt=MM, fitted=got)
    by = {r["display_name"]: r["shower_wall_membrane_m2"] for r in wet["rooms"]}
    assert by["ENS"] == 0.0 and by["ROOM (no name on plan)"] > 0


def test_benches_are_measured_and_the_window_is_left_out_of_the_splashback():
    kitchen = room("KITCHEN", "k", 0, 0, 500, 500)
    found = [fitting("kitchen_bench", 0, 0, 400, 60, wall_side="north"), fitting("kitchen_island", 100, 200, 340, 290), fitting("kitchen_sink", 150, 210, 200, 250),
             fitting("cooktop", 50, 5, 110, 55)]
    window = {"opening_category": "window", "bounds_pdf_pts": (100, -12, 200, 0)}
    got = fitted_rooms(found, [kitchen], [window], MM)
    assert got["splashback_m2"]["kitchen"] == pytest.approx(3.0 * 0.6)
    cab = compute_detailed_cabinetry_measurements_for(kitchen, got)
    assert (cab["kitchen_cabinetry_run_lm"], cab["estimated_benchtop_area_m2"], cab["benches_allowed_for"]) == (6.4, pytest.approx(4.0 * 0.6 + 2.4 * 0.9), 0)
    rows = {}
    add_fitting_rows(lambda key, section, item, q, unit, trades, **more: rows.update({key: (q, more.get("status"))}), {"fitted_rooms": got, "detailed_cabinetry": cab}, estimate="E", measured="M")
    assert rows["cabinetry_run.kitchen"] == (4.0, "M") and rows["cabinetry_run.island"] == (pytest.approx(2.4), "M") and rows["bench_cut_outs"][0] == 2
    assert "overheads" not in rows


def compute_detailed_cabinetry_measurements_for(region, fitted):
    import tempfile
    from pathlib import Path

    import fitz

    with tempfile.TemporaryDirectory() as at:
        path = Path(at) / "plan.pdf"
        with fitz.open() as doc:
            doc.new_page()
            doc.save(path)
        return compute_detailed_cabinetry_measurements(path, regions=[region], cabinetry_takeoff={"assemblies": [{"region_id": region["region_id"], "cabinetry_type": "kitchen_joinery"}]},
                                                       mm_per_pt=MM, fitted=fitted)


def test_a_walk_in_robe_is_shelved_down_both_sides_and_a_bedroom_is_not_a_robe():
    got = robe_shelving([room("ROBE", "a", 0, 0, 200, 60), room("WIR", "w", 0, 100, 300, 300), room("BED 1 / ROBE", "c", 0, 400, 400, 800)], MM)
    assert [(r["room"], r["shelf_lm"]) for r in got] == [("ROBE", 2.0), ("WIR", 6.0)]


def test_each_wet_room_gets_its_own_tiles_and_a_wall_nobody_gives_stays_empty():
    wet = compute_ncc_waterproofing_takeoff([BATH, ENS], [], mm_per_pt=MM)["rooms"]
    floors = [{"region_id": "b", "flooring_finish": "tiles", "finished_installation_area_m2": 6.0}]
    split = {"wall_tiling_status": "MEASURED_FROM_ELEVATIONS", "wall_tiling_drawn": {"by_room_m2": {"ENSUITE": 18.0}}}
    bath, ens = tiles_by_room(wet, split, [], floors, (300, 600))
    assert (bath["floor_tiles_m2"], bath["wall_tiles_m2"], bath["adhesive_20kg_bags"], bath["tiles_no"]) == (6.0, None, 2, 37)
    assert (ens["floor_tiles_m2"], ens["wall_tiles_m2"], ens["tiles_no"]) == (None, 18.0, 110)


def test_one_printed_tile_size_is_used_and_two_are_not_chosen_between():
    assert printed_tile_size(["300 x 600 WALL TILES"]) == (300, 600)
    assert printed_tile_size(["300 x 600 WALL TILES", "450x450 FLOOR TILES"]) is None


def test_a_fridge_space_is_counted_where_it_is_labelled_inside_the_house():
    words = [(50, 50, 60, 58, "FR."), (52, 60, 62, 66, "FR"), (900, 900, 910, 908, "FR")]
    assert tall_units(words, [BATH]) == {"Fridge space": 1}


def test_a_vanity_belongs_to_the_bathroom_beside_it_and_a_bathroom_without_one_is_told():
    bath, bed = room("BATH", "b", 0, 0, 300, 145), room("BED 1", "d", 0, 175, 300, 500)
    vanity = fitting("vanity", 100, 147, 220, 192)
    got = fitted_rooms([vanity], [bath, bed, ENS, room("ENS TOILET", "t", 600, 0, 700, 300)], [], MM)
    assert [r["room"] for r in got["rooms"]] == ["BATH"] and got["bathrooms_without_a_vanity"] == ["e"] and got["bathrooms_to_check"] == ["ENS"]
    living = room("LDRY / LIVING", "l", 1000, 0, 1600, 500)
    assert fitted_rooms([fitting("kitchen_sink", 1100, 10, 1150, 50)], [living], [], MM)["kitchens_without_a_bench"] == ["LDRY / LIVING"]


def test_overhead_cupboards_are_measured_where_they_are_drawn_less_the_window():
    kitchen = room("KITCHEN", "k", 0, 0, 500, 500)
    window = {"opening_category": "window", "bounds_pdf_pts": (100, -12, 200, 0)}
    got = fitted_rooms([fitting("kitchen_bench", 0, 0, 400, 60, wall_side="north"), fitting("overhead_cupboard", 0, 0, 400, 33, wall_side="north")], [kitchen], [window], MM)
    assert got["overheads_lm"] == 3.0 and got["kitchen_bench_lm"] == 4.0
    rows = {}
    add_fitting_rows(lambda key, section, item, q, unit, trades, **more: rows.update({key: (q, more.get("status"))}), {"fitted_rooms": got, "detailed_cabinetry": {"overheads_named": True}}, estimate="E", measured="M")
    assert rows["overheads"] == (3.0, "M")
