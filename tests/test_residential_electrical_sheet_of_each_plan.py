"""A set with an electrical sheet for each unit or storey: each floor plan takes its own sheet's points, never the sum of them all."""
import fitz

import pb_residential_electrical_legend as legend
from pb_residential_complete_trades import extract_electrical_and_plumbing_fixtures
from pb_residential_electrical_legend import sheets_of_this_plan
from pb_residential_takeoff_schedule import points_listed_on_each_plan


def test_the_sheet_titled_for_this_unit_or_storey_is_the_one():
    units = {23: ["Unit 1 - Electrical Plan", "Electrical Legend"], 28: ["Unit 2 - Electrical Plan"]}
    assert sheets_of_this_plan(units, ["Unit 2 - Floor Plan", "Floor Plan Legend - U1"]) == [28]
    storeys = {10: ["ELECTRICAL LEGEND", "GROUND FLOOR ELECTRICAL PLAN"], 11: ["FIRST FLOOR ELECTRICAL PLAN"]}
    assert sheets_of_this_plan(storeys, ["GROUND LEVEL FLOOR PLAN"]) == [10]
    assert sheets_of_this_plan(units, ["UNIT 1 GROUND FLOOR PLAN"]) == [23]


def test_all_the_sheets_are_kept_where_it_is_not_plain():
    storeys = {10: ["GROUND FLOOR ELECTRICAL PLAN"], 11: ["FIRST FLOOR ELECTRICAL PLAN"]}
    for sheets, plan in ((storeys, ["FLOOR PLAN"]), (storeys, ["SECOND FLOOR PLAN"]), (storeys, ["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"]),
                         ({10: ["GROUND FLOOR ELECTRICAL PLAN"], 11: ["ELECTRICAL PLAN"]}, ["GROUND FLOOR PLAN"]),
                         ({10: ["GROUND FLOOR ELECTRICAL PLAN"], 11: ["GROUND FLOOR ELECTRICAL PLAN"]}, ["GROUND FLOOR PLAN"]),
                         ({10: ["Refer to ground floor electrical plan"], 11: ["FIRST FLOOR ELECTRICAL PLAN"]}, ["GROUND FLOOR PLAN"])):
        assert sheets_of_this_plan(sheets, plan) == [10, 11]
    assert sheets_of_this_plan({10: ["ELECTRICAL PLAN"]}, ["GROUND FLOOR PLAN"]) == [10]


def test_each_plan_gets_its_own_points(tmp_path, monkeypatch):
    doc = fitz.open()
    for title in ("GROUND FLOOR PLAN", "FIRST FLOOR PLAN", "GROUND FLOOR ELECTRICAL PLAN", "FIRST FLOOR ELECTRICAL PLAN"):
        doc.new_page().insert_text((50, 50), title)
    doc.save(tmp_path / "p.pdf")
    row = lambda n: [{"item": "DOWNLIGHT", "group": "downlight_led", "count": n}]
    monkeypatch.setattr(legend, "electrical_legend_quantities", lambda _p: [{"page_index": 2, "rows": row(39)}, {"page_index": 3, "rows": row(30)}])
    read = [extract_electrical_and_plumbing_fixtures(tmp_path / "p.pdf", floor_plan_page_index=i)["electrical"] for i in (0, 1)]
    assert [(e["total_fixture_count"], e["source_pages"], e["one_building"]) for e in read] == [(39, [3], True), (30, [4], True)]


def test_only_the_plan_that_took_every_sheet_is_in_doubt():
    def held(*sheets):
        plans = [{"rows": [{"key": "electrical", "of": "", "quantity": 5.0, "status": "Measured", "note": ""}]} for _ in sheets]
        points_listed_on_each_plan(plans, sheets)
        return [p["rows"][0]["status"] == "Needs review" for p in plans]

    assert held([3], [4]) == [False, False]
    assert held([3, 4], [3, 4]) == [True, True]
    assert held([3], [3, 4]) == [False, True]
    assert held([3], []) == [False, False]
