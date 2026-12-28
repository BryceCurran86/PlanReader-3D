"""Points the app cannot tell apart are counted by the estimator, and go into the rows, the total and the price together."""
import copy

import fitz

from pb_residential_electrical_counts import NOT_IN_THE_LEGEND, plan_with_the_counted_points, save_counts, saved_counts, to_be_counted, with_counts

SWITCH, TUBE = "LIGHT SWITCH", "FLUORESCENT LIGHT"


def _row(key, quantity, status, of="electrical", note=""):
    return {"key": key, "section": "Electrical and plumbing", "item": key, "quantity": quantity, "unit": "No.", "trades": [], "kind": "part" if of else "total",
            "of": of, "status": status, "note": note}


def _report(levels=(), note="Counted from the symbols"):
    read = {"counts_by_type": {"gpo_power_point": 10, "other_light": 2}, "total_fixture_count": 12, "symbols_not_told_apart": [SWITCH, TUBE], "symbol_pages": [1],
            "drawn_symbols": [{"item": "SINGLE GPO", "points_pdf_pts": [[50.0, 50.0]], "page_index": 0}]}
    line = {"rate_key": "electrical_fixtures", "quantity": 12.0, "waste_pct": 0.0, "effective_quantity": 12.0, "unit_rate": 145.0, "subcontract_rate": 145.0,
            "labour_rate": 0.0, "material_rate": 0.0, "line_total": 1740.0, "check_first": note}
    cost = {"lines": [{"rate_key": "floor", "line_total": 1000.0}, line], "subcontract_subtotal_ex_gst": 2740.0, "subtotal_ex_gst": 2740.0, "margin_pct": 0.0, "gst_pct": 10.0,
            "grand_total_inc_gst": 3014.0}
    schedule = {"levels_on_this_plan": list(levels), "checks": [{"check": "Electrical points add up", "total": 12, "sum_of_parts": 12, "difference": 0, "passed": True}],
                "rows": [_row("electrical", 12.0, "Needs review", of="", note=note), _row("electrical.gpo_power_point", 10.0, "Estimate"),
                         _row("electrical.other_light", 2.0, "Needs review"), _row("plumbing", 3.0, "Estimate", of="")]}
    return {"pages": [{"page_index": 2, "residential_review": {"live_trade_costing": copy.deepcopy(cost), "unified_nine_trade_takeoff": {
        "schedule": schedule, "live_trade_costing": cost, "complete_trades": {"electrical_and_plumbing": {"electrical": read}}}}}]}


def test_the_counts_go_into_the_rows_the_total_and_the_price():
    out = with_counts(_report(), {"2": {SWITCH: 25, TUBE: 1, NOT_IN_THE_LEGEND: 5}})
    nine = out["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]
    rows = {r["key"]: r for r in nine["schedule"]["rows"]}
    assert rows["electrical"]["quantity"] == 43.0 and rows["electrical"]["status"] == "Estimate"
    assert rows["electrical.other_light"]["quantity"] == 8.0 and rows["electrical.other_light"]["status"] == "Confirmed by you"
    assert "5 Any other light" in rows["electrical.other_light"]["note"]
    switches = next(r for r in rows.values() if "25 Light switch" in r["note"])
    assert switches["quantity"] == 25.0 and switches["of"] == "electrical"
    assert rows["electrical.gpo_power_point"]["quantity"] == 10.0
    assert nine["schedule"]["rows_needing_review"] == 0 and to_be_counted(out) == []
    for cost in (nine["live_trade_costing"], out["pages"][0]["residential_review"]["live_trade_costing"]):
        assert cost["lines"][1]["line_total"] == 6235.0 and "check_first" not in cost["lines"][1]
        assert cost["subtotal_ex_gst"] == 7235.0 == cost["subcontract_subtotal_ex_gst"] and cost["grand_total_inc_gst"] == 7958.5


def test_nothing_is_added_until_every_item_has_a_number():
    before = _report()
    assert with_counts(copy.deepcopy(before), {"2": {SWITCH: 25}}) == before
    assert with_counts(copy.deepcopy(before), {}) == before


def test_none_on_the_plan_settles_the_lines_without_adding_any():
    rows = with_counts(_report(), {"2": {SWITCH: 0, TUBE: 0, NOT_IN_THE_LEGEND: 0}})["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"]
    assert [r["quantity"] for r in rows if r["key"].startswith("electrical")] == [12.0, 10.0, 2.0]
    assert not any(r["status"] == "Needs review" for r in rows)


def test_a_sheet_whose_points_belong_to_several_floors_is_not_asked_about():
    assert to_be_counted(_report(levels=("1", "2"))) == []
    assert to_be_counted(_report(note="This count is for the whole set and is listed again on each floor plan, so order it once.")) == []


def test_the_counts_are_kept_for_the_drawing(tmp_path):
    save_counts(tmp_path, "a" * 64, "2", {SWITCH: 3})
    save_counts(tmp_path, "a" * 64, "3", {TUBE: 1})
    assert saved_counts(tmp_path, "a" * 64) == {"2": {SWITCH: 3}, "3": {TUBE: 1}} and saved_counts(tmp_path, "b" * 64) == {}


def test_what_was_counted_is_ringed_on_the_plan(tmp_path):
    doc = fitz.open()
    doc.new_page(width=100, height=100)
    doc.save(tmp_path / "p.pdf")
    wanted = to_be_counted(_report())[0]
    pix = fitz.Pixmap(plan_with_the_counted_points(tmp_path / "p.pdf", wanted, 1))
    assert pix.pixel(100 + 18, 100) != (255, 255, 255) and pix.pixel(20, 20) == (255, 255, 255)
