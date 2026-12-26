"""Floors lined up by the site and grid lines both sheets draw, and plans that stand for several levels."""
import fitz
import pytest
from shapely.geometry import box

from pb_residential_complete_trades import aggregate_multistorey_building_takeoff
from pb_residential_roof_exterior_costing import cost_for_levels
from pb_residential_shared_sheet_lines import (
    offset_by_shared_lines,
    sheet_frame,
    sheet_lines,
)
from pb_residential_storey_footprints import (
    sheet_storey_title,
    storey_span,
    storeys_by_their_outer_walls,
)

MM = 100.0
BOUNDARY = [(-20, -30, 170, -25), (170, -25, 180, 120), (-25, 125, 180, 120), (-25, 125, -20, -30)]
GRID = [(x, -20.0, x, 110.0) for x in (0, 45, 80, 150)] + [(-15.0, y, 160.0, y) for y in (0, 35, 100)]
LINES = {tuple(float(v) for v in s) for s in BOUNDARY + GRID}
slid = lambda lines, x, y: {(a + x, b + y, c + x, d + y) for a, b, c, d in lines}


def test_one_offset_puts_every_shared_line_on_its_twin():
    assert offset_by_shared_lines(box(0, 0, 150, 100), box(12, -7, 90, 80), MM, LINES, slid(LINES, 12, -7)) == (-12, 7)


def test_a_sheet_stored_turned_gives_its_lines_where_the_walls_are_traced():
    with fitz.open() as doc:
        page = doc.new_page(width=842, height=1191)
        page.draw_line((100, 200), (100, 500))
        flat = sheet_lines(page)
        page.set_rotation(270)
        assert sheet_lines(page) == flat == {(100.0, 200.0, 100.0, 500.0)}


def test_lines_of_the_sheet_frame_prove_nothing():
    assert sheet_frame([LINES, LINES, set()]) == LINES
    assert offset_by_shared_lines(box(0, 0, 150, 100), box(0, 0, 90, 80), MM, LINES, LINES, LINES) is None


def test_an_even_grid_that_fits_one_bay_along_nearly_as_well_is_no_proof():
    even = {(float(x), 0.0, float(x), 100.0) for x in range(0, 200, 20)} | {(0.0, float(y), 400.0, float(y)) for y in (0, 100)}
    assert offset_by_shared_lines(box(0, 0, 150, 100), box(0, 0, 150, 100), MM, even, even) is None


def test_few_lines_or_one_direction_are_no_proof():
    upright = {(float(x * x), 0.0, float(x * x), 100.0) for x in range(1, 12)}
    assert offset_by_shared_lines(box(0, 0, 150, 100), box(0, 0, 150, 100), MM, upright, upright) is None
    few = set(sorted(LINES)[:5])
    assert offset_by_shared_lines(box(0, 0, 150, 100), box(0, 0, 150, 100), MM, few, few) is None


@pytest.mark.parametrize("title,span", [
    ("LEVEL 1, 2 & 3 PLAN", (1, 3)), ("Level 5-6 (Typical) GA Plan", (5, 6)), ("GROUND FLOOR PLAN", (0, 0)), ("Basement 2 GA Plan", (-2, -2)),
    ("Roof Terrace GA Plan", (60, 60)), ("LEVEL 1 & 3 PLAN", None), ("TYPICAL FLOOR PLAN", None), ("Ground Floor Plan (Units 1-4)", None)])
def test_the_storeys_a_title_names(title, span):
    assert storey_span(title) == span


def test_a_sheets_own_plan_title_beats_the_smaller_storey_label():
    assert sheet_storey_title(["Level 1", "Level 1-3 (Typical) GA Plan", "notes"]) == "Level 1-3 (Typical) GA Plan"
    assert sheet_storey_title(["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"]) is None
    assert sheet_storey_title(["GROUND FLOOR SLAB PLAN", "EXISTING GROUND FLOOR PLAN"]) is None


def level(i, ring):
    return {"status": "CANDIDATE", "page_index": i, "mm_per_pt": MM, "regions": [{}], "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}}


LOWER = [[0, 0], [150, 0], [150, 100], [0, 100]]
ODD = [[20, 10], [165, 25], [160, 90], [90, 70], [25, 95]]            # no wall of it stands on the lower one, and it reaches past it


def test_a_floor_that_overhangs_the_one_below_is_stacked_by_the_shared_lines():
    pages, titles = [level(0, LOWER), level(1, ODD)], {0: "GROUND FLOOR PLAN", 1: "LEVEL 1-3 PLAN"}
    assert storeys_by_their_outer_walls(pages, titles) == {}
    out = storeys_by_their_outer_walls(pages, titles, lines_on=lambda a, b: (LINES, LINES, set()))
    assert out[1]["storey_below"] and out[0]["outline_above"].bounds == pytest.approx((20, 10, 165, 95))
    assert out[0]["stacked_by"] == "outer_walls_and_shared_lines"


def test_a_floor_reaching_past_a_basement_may_stand_on_the_ground_so_it_is_not_stacked():
    pages, titles = [level(0, LOWER), level(1, ODD)], {0: "BASEMENT 1 PLAN", 1: "GROUND FLOOR PLAN"}
    assert storeys_by_their_outer_walls(pages, titles, lines_on=lambda a, b: (LINES, LINES, set())) == {}


def test_storeys_that_overlap_or_leave_a_gap_are_not_stacked():
    lines_on = lambda a, b: (LINES, LINES, set())
    for upper in ("LEVEL 2-4 PLAN", "LEVEL 3 PLAN"):
        assert storeys_by_their_outer_walls([level(0, LOWER), level(1, LOWER)], {0: "LEVEL 1-2 PLAN" if "2-4" in upper else "LEVEL 1 PLAN", 1: upper},
                                            lines_on=lines_on) == {}


def cost():
    line = lambda key, q, rate: {"rate_key": key, "quantity": q, "effective_quantity": q, "labour_rate": 0, "material_rate": 0, "subcontract_rate": rate,
                                 "unit_rate": rate, "line_total": q * rate}
    return {"lines": [line("flooring_standard", 100.0, 10.0), line("gutters_eaves", 40.0, 5.0)], "subtotal_ex_gst": 1200.0, "subcontract_subtotal_ex_gst": 1200.0,
            "margin_pct": 0.0, "gst_pct": 10.0, "grand_total_inc_gst": 1320.0}


def test_one_plan_for_three_levels_is_priced_three_times_with_one_roof():
    before = cost()
    out = cost_for_levels(before, [1, 2, 3])
    assert [x["quantity"] for x in out["lines"]] == [300.0, 40.0]
    assert (out["subtotal_ex_gst"], out["subcontract_subtotal_ex_gst"], out["grand_total_inc_gst"]) == (3200.0, 3200.0, 3520.0)
    assert "levels 1, 2, 3" in out["lines"][0]["check_first"] and not out["lines"][1].get("check_first")
    assert before == cost() and cost_for_levels(before, []) == before


def test_the_building_rollup_counts_every_level_the_plan_stands_for():
    ledger = [{"trade": "5_floors", "primary_quantity": 100.0, "unit": "m²"}, {"trade": "13_slab_footings_siteworks", "primary_quantity": 90.0, "unit": "m²"}]
    page = {"status": "CANDIDATE", "page_index": 4, "residential_review": {
        "live_trade_costing": cost(), "unified_nine_trade_takeoff": {"trade_ledger": ledger, "schedule": {"levels_on_this_plan": [1, 2, 3]}}}}
    out = aggregate_multistorey_building_takeoff({"pages": [page]})
    assert out["storey_count"] == 3 and out["combined_grand_total_inc_gst"] == 3520.0 and out["levels"][0]["floor_m2"] == 300.0
    assert {t["trade"]: t["quantity"] for t in out["combined_trade_totals"]} == {"5_floors": 300.0, "13_slab_footings_siteworks": 90.0}
