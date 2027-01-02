import csv
import io
import types

import pytest

import pb_region as R
from pb_residential_commercial_outputs import export_accounting_connectors, export_formula_boq_xlsx, generate_client_quote_pdf
from pb_residential_roof_exterior_costing import compute_live_trade_costing, export_priced_boq_csv

TAKE = {"measurements": {"total_ceiling_area_m2": 100.0}, "architraves": {"total_architrave_lm": 50.0}}


@pytest.fixture(autouse=True)
def _back_home():
    yield
    R.set_region(R.AUSTRALIA)


def _cost(code, **rates):
    R.set_region(R.region_for(code))
    return compute_live_trade_costing(TAKE, rate_overrides=rates)


def test_australia_is_untouched():
    for said in ("Total Ex GST (AUD)", "$1,200.00 for 12.5 m\u00b2", "AS 1684.2", "ROBE"):
        assert R.say(said) == said and R.heading(said) == said
    rows = [{"Item": "Ceiling", "Quantity": 12.0, "Unit": "m\u00b2"}]
    assert R.local_rows(rows) is rows and R.measure(3, "m\u00b2") == (3, "m\u00b2")
    cost = _cost("AU")
    assert cost["currency"] == "AUD" and cost["gst_pct"] == 10.0 and cost["subtotal_ex_gst"] == 100 * 25 + 50 * 15


@pytest.mark.parametrize("code,was,now", [
    ("US", "Total Inc GST (AUD)", "Total Inc sales tax (USD)"), ("US", "12.5 m\u00b2 at 2,400 mm high", "134.5 sq ft at 7'-10 1/2\" high"), ("US", "35 x 90 mm", "1 3/8\" x 3 9/16\""),
    ("US", "to AS 1684.2", "to Australian AS 1684.2"), ("US", "membrane (NCC 2022)", "membrane"), ("US", "2.5 m wide", "8.2 ft wide"), ("US", "5 m/day", "5 m/day"),
    ("GB", "$1,200.00 inc GST", "\u00a31,200.00 inc VAT"), ("GB", "12.5 m\u00b2", "12.5 m\u00b2"), ("GB", "A$299/month", "A$299/month"), ("NZ", "ABN, AS/NZS 3000", "NZBN, AS/NZS 3000"),
    ("CA", "GST (13%)", "GST/HST (13%)")])
def test_wording(code, was, now):
    R.set_region(R.region_for(code))
    assert R.say(was).replace("0'-", "") == now.replace("0'-", "")


def test_tables_are_shown_in_feet_and_the_saved_rows_are_not_changed():
    R.set_region(R.region_for("US"))
    rows = [{"Item": "Ceiling", "Quantity": 10.0, "Unit": "m\u00b2"}, {"Item": "Doors", "Quantity": 3, "Unit": "No."}]
    assert R.local_rows(rows) == [{"Item": "Ceiling", "Quantity": 107.6391, "Unit": "sq ft"}, {"Item": "Doors", "Quantity": 3, "Unit": "No."}] and rows[0]["Unit"] == "m\u00b2"
    assert R.local_row({"Room": "BED 1", "Floor m\u00b2": 10.0, "Width (mm)": 3810}) == {"Room": "BED 1", "Floor sq ft": 107.6391, "Width (ft-in)": "12'-6\""}
    R.show_rooms_of({"room_names_on_plan": {"ROBE": "CLOSET"}})
    assert R.say("BED 1 / ROBE") == "BED 1 / CLOSET"


def test_canada_can_be_kept_in_metres():
    R.set_region(R.region_for("CA", feet=False))
    assert R.measure(10.0, "m\u00b2") == (10.0, "m\u00b2") and R.say("2,400 mm") == "2,400 mm"


def test_no_australian_price_or_tax_reaches_another_country():
    for code, currency, tax in (("US", "USD", 0.0), ("GB", "GBP", 20.0), ("NZ", "NZD", 15.0), ("CA", "CAD", 0.0)):
        cost = _cost(code)
        assert (cost["currency"], cost["gst_pct"], cost["subtotal_ex_gst"]) == (currency, tax, 0.0)
        assert {ln["rate_source"] for ln in cost["lines"]} == {"No rate entered yet"}


def test_a_job_with_no_tax_is_not_given_ten_per_cent():
    R.set_region(R.AUSTRALIA)
    cost = compute_live_trade_costing(TAKE, gst_pct=0.0)
    assert cost["gst_amount"] == 0.0
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(export_formula_boq_xlsx({}, cost)))
    assert book["Executive Summary"]["B10"].value == 0.0


def test_a_rate_typed_per_square_foot_is_saved_per_square_metre_and_every_total_agrees():
    R.set_region(R.region_for("US"))
    saved = R.metric_rate(2.5, "m\u00b2")
    assert R.rate(saved, "m\u00b2") == pytest.approx(2.5)
    cost = _cost("US", ceilings_lined=26.91, architraves=10.0)
    shown = R.costing_in_local_units(cost)
    for line in shown["lines"]:
        assert line["quantity"] * line["unit_rate"] == pytest.approx(line["line_total"], abs=0.01) and line["unit"] in ("sq ft", "lin ft")
    rows = list(csv.reader(io.StringIO(export_priced_boq_csv(cost))))
    assert rows[0][4] == "Unit Rate (USD)" and ["sq ft", "lin ft"] == [r[3] for r in rows[1:3]]
    import openpyxl
    sheet = openpyxl.load_workbook(io.BytesIO(export_formula_boq_xlsx({}, cost)))["Trade Costing"]
    assert sheet["G2"].value == "sq ft" and sheet["D2"].value == pytest.approx(1076.391, abs=0.01)


def test_quotes_and_accounts_follow_the_country():
    import fitz
    cost = _cost("GB", ceilings_lined=20.0)
    pdf = fitz.open(stream=generate_client_quote_pdf(cost, project_meta={"project_name": "Job"}, company_profile={"company_abn": "0123"}), filetype="pdf")
    said = " ".join(" ".join(p.get_text() for p in pdf).split())
    assert "\u00a32,000.00" in said and "VAT (20%)" in said and "Company number: 0123" in said and "GST" not in said and "AUD" not in said
    accounts = export_accounting_connectors(cost)
    assert "GST on Income" not in accounts["xero_csv"] and '"Currency": "GBP"' in accounts["simpro_json"]
    us = fitz.open(stream=generate_client_quote_pdf(_cost("US", ceilings_lined=20.0), project_meta={}), filetype="pdf")
    assert round(us[0].rect.height) == 792 and "sq ft" in us[0].get_text()


def test_the_country_comes_from_jobhub():
    bridge = types.SimpleNamespace(table_names=lambda: ["organization_settings"], query=lambda sql, params: [{"setting_value": "GB"}] if params == (4,) else [])
    assert R.company_region(bridge, 4).code == "GB" and R.company_region(bridge, 5) is None and R.company_region(None, 4) is None


def test_a_published_house_carries_its_country_and_is_repriced_in_it(tmp_path):
    import json
    from pb_vr_local_suite_server import publish_workspace_to_local_vr
    from pb_vr_ordered_geometry_exporter import recalculate_takeoff_from_vr_draft
    scope = dict(workspaceId="w", projectId="p", documentId="d", revisionId="r", snapshotId="s", sourceSha256="a" * 64, modelRevision=1)
    wall = {"proposalId": "1", "start": [0, 0], "end": [5, 0], "heightM": 2.4, "openings": [], "assembly": {"thicknessMm": 90}}
    house = {"geometry": {"walls": [wall], "ceilings": []}}
    for code in ("AU", "GB"):
        R.set_region(R.region_for(code))
        publish_workspace_to_local_vr("house-" + code.lower(), manifest={"scope": scope}, design_draft=house, workspaces_root=tmp_path)
    R.set_region(R.AUSTRALIA)
    assert "region" not in json.loads((tmp_path / "house-au" / "review_scene.json").read_text(encoding="utf-8")) and not (tmp_path / "house-au" / "base_costing.json").exists()
    assert json.loads((tmp_path / "house-gb" / "review_scene.json").read_text(encoding="utf-8"))["region"] == {"code": "GB", "feet": False, "rooms": {}, "taxPercent": 20}
    price = recalculate_takeoff_from_vr_draft(json.loads((tmp_path / "house-gb" / "base_costing.json").read_text(encoding="utf-8")), house)
    assert price["gst_pct"] == 20 and price["grand_total_inc_gst"] == 0.0 and R.current() is R.AUSTRALIA


def test_the_take_offs_own_columns_are_named_and_converted_together():
    rows = [{"element": "Walls", "quantity": 10.0, "unit": "m\u00b2", "rate": 20.0, "value_ex_gst": 200.0}]
    levels = [{"level": "Ground", "m2": 10.0, "floor_m2": 5.0, "lm": 2.0, "paint_litres": 4.0, "gst": 20.0, "total_inc_gst": 220.0}]
    assert R.local_rows(levels) is levels
    R.set_region(R.region_for("US"))
    row = R.local_rows(rows)[0]
    assert row["unit"] == "sq ft" and row["quantity"] * row["rate"] == pytest.approx(row["value_ex_sales_tax"], abs=0.01)
    level = R.local_rows(levels)[0]
    assert level["sq_ft"] == pytest.approx(107.6391) and level["floor_sq_ft"] == pytest.approx(53.8196) and level["lin_ft"] == pytest.approx(6.5617) and level["total_inc_sales_tax"] == 220.0 and level["sales_tax"] == 20.0
    import pandas as pd
    assert list(R.local_rows(pd.DataFrame(levels)).columns) == list(level) and R.local_rows(pd.DataFrame(columns=["m2"])).empty
