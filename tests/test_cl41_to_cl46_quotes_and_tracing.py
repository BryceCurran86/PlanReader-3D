"""CL41 to CL46: nothing counted twice, every file agrees to the cent, nothing unsettled goes out as firm, every line can be followed back."""
from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

import fitz
import pytest

from pb_residential_commercial_outputs import (
    export_accounting_connectors, generate_client_quote_pdf, generate_visual_audit_evidence_pdf,
)
from pb_residential_line_places import ADDS_UP, NO_PLACE, READ_ON, WORKED_OUT, line_places, places_table
from pb_residential_roof_exterior_costing import compute_live_trade_costing

ROOF = {"roof_and_drainage": {"sloped_main_roof_sheeting_area_m2": 123.4567, "fascia_lm": 18.4449, "gutter_lm": 18.4451, "downpipe_count": 2}}


def _cost(margin=0.0, waste=7.5, gst=10.0):
    return compute_live_trade_costing({}, roof_exterior=ROOF, lms_splits={"gutters": {"waste_pct": waste}}, margin_pct=margin, gst_pct=gst)


def _said(pdf):
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return " ".join(" ".join(p.get_text() for p in doc).split())


@pytest.mark.parametrize("margin,waste,gst", [(0.0, 0.0, 10.0), (15.0, 7.5, 10.0), (12.5, 3.3, 10.0), (8.0, 5.0, 0.0)])
def test_every_accounting_file_comes_to_the_quote(margin, waste, gst):
    cost = _cost(margin, waste, gst)
    ex, inc = Decimal(str(cost["total_ex_gst"])), Decimal(str(cost["grand_total_inc_gst"]))
    files = export_accounting_connectors(cost)
    cents = lambda x: Decimal(str(x)).quantize(Decimal("0.01"), "ROUND_HALF_UP")
    xero = [cents(Decimal(r["*Quantity"]) * Decimal(r["*UnitAmount"])) for r in csv.DictReader(io.StringIO(files["xero_csv"]))]
    assert sum(xero) == cents(ex)
    assert sum(Decimal(r["Inc-Tax Total"]) for r in csv.DictReader(io.StringIO(files["myob_csv"]))) == cents(inc)
    simpro = json.loads(files["simpro_json"])
    assert sum(cents(i["TotalExTax"]) for c in simpro["CostCentres"] for i in c["Items"]) == cents(ex) == cents(simpro["SubtotalExTax"])
    build = list(csv.DictReader(io.StringIO(files["buildxact_csv"])))
    assert sum(cents(Decimal(r["Quantity"]) * Decimal(r["Unit Cost"])) for r in build) == cents(cost["subtotal_ex_gst"])
    assert {Decimal(r["Markup %"]) for r in build} == {Decimal(str(margin))} and {Decimal(r["Tax %"]) for r in build} == {Decimal(str(gst))}


def test_no_line_is_priced_twice():
    keys = [ln["rate_key"] for ln in _cost()["lines"]]
    assert keys and len(keys) == len(set(keys))


def test_a_quote_with_unsettled_items_is_never_firm():
    cost, signed, meta = _cost(), {"approved_for_quote": True, "estimator_name": "A. Estimator"}, {"project_name": "Sample house"}
    for ln in cost["lines"]:
        ln.pop("check_first", None)
    firm = "APPROVED FOR CLIENT QUOTATION"
    assert firm in _said(generate_client_quote_pdf(cost, project_meta=meta, signoff=signed))
    assert firm not in _said(generate_client_quote_pdf(cost, project_meta=meta))
    assert firm not in _said(generate_client_quote_pdf(cost, project_meta=meta, signoff=signed, unresolved=1))
    assert firm not in _said(generate_client_quote_pdf(cost, project_meta=meta, signoff={**signed, "acknowledgement_only": True}))
    cost["lines"][0]["check_first"] = "Height not read"
    assert firm not in _said(generate_client_quote_pdf(cost, project_meta=meta, signoff=signed))


def _page():
    box = lambda x, w: [[x, 0], [x + w, 0], [x + w, 100], [x, 100], [x, 0]]
    row = lambda key, item, q, unit="m²", note="": {"key": key, "section": "S", "item": item, "quantity": q, "unit": unit, "status": "Measured", "note": note}
    opening = lambda n, kind, x: {"opening_id": n, "opening_category": kind, "bounds_pdf_pts": [x, 0, x + 10, 3], "takeoff_width_mm": 900.0, "opening_height_mm": 2100.0}
    return {"page_index": 2, "mm_per_pt": 35.0, "regions": [{"region_id": "a", "polygon_pdf_pts": box(0, 100), "area_m2": 10.0}, {"region_id": "b", "polygon_pdf_pts": box(100, 50), "area_m2": 5.0}],
            "exterior_wall_envelope": {"outer_ring_pdf_pts": box(0, 150)[:4], "perimeter_m": 17.5},
            "residential_review": {"unified_nine_trade_takeoff": {
                "measurements": {"floor_measurements": [{"region_id": "a", "display_name": "LIVING", "finished_installation_area_m2": 10.0, "flooring_finish": "carpet"},
                                                        {"region_id": "b", "display_name": "ENS", "finished_installation_area_m2": 5.0, "flooring_finish": "tiles"}]},
                "openings": [opening("w1", "window", 20), opening("w2", "window", 40), opening("d1", "door", 90)],
                "roof_and_exterior": {"roof_and_drainage": {"roof_plan_reading": {"page_index": 6}}},
                "schedule": {"rows": [row("floor", "Total floor", 15.0), row("floor.tiles", "Tiles", 5.0), row("floor.carpet", "Carpet", 11.0), row("openings.window", "Windows", 2.0, "No."),
                                      row("sills", "Sills", 1.8, "lm"), row("roof", "Roof", 20.0), row("pipe.waste", "Waste pipe", 9.0, "lm")]}}}}


def test_every_line_is_followed_back_to_its_places():
    got = {x["key"]: x for x in line_places(_page())}
    assert len(got) == 7
    assert got["floor"]["places"] == ["LIVING", "ENS"] and got["floor"]["note"] == ADDS_UP
    assert got["floor.tiles"]["places"] == ["ENS"] and got["floor.tiles"]["adds_up"]
    assert not got["floor.carpet"]["adds_up"] and got["floor.carpet"]["note"] == WORKED_OUT      # 10 measured is not the 11 stated
    assert len(got["openings.window"]["places"]) == 2 and got["openings.window"]["adds_up"]
    assert len(got["sills"]["rings"]) == 2 and got["sills"]["note"] == WORKED_OUT
    assert got["roof"]["note"] == READ_ON + "7" and got["pipe.waste"]["note"] == NO_PLACE


def test_the_spreadsheet_gives_the_page_and_the_box():
    table = {r["Line"]: r for r in places_table(_page())}
    assert table["S: Tiles"]["PDF page"] == 3 and table["S: Tiles"]["Box on page (points)"] == "100.0, 0.0, 150.0, 100.0"
    assert table["S: Waste pipe"]["Box on page (points)"] == ""


def test_the_audit_pack_carries_the_coloured_plan():
    with fitz.open() as doc:
        png = doc.new_page(width=300, height=200).get_pixmap().tobytes("png")
    with fitz.open(stream=generate_visual_audit_evidence_pdf({"page_index": 0}, overlay_png_bytes=png), filetype="pdf") as doc:
        assert any(p.get_images() for p in doc)
        assert "Walls (Blue)" in " ".join(p.get_text() for p in doc)


def test_the_coloured_sheets_put_frames_and_slopes_where_they_belong():
    from pb_residential_sheet_overlays import frames_read, slopes_read

    page = _page()
    roof = page["residential_review"]["unified_nine_trade_takeoff"]["roof_and_exterior"]["roof_and_drainage"]["roof_plan_reading"]
    roof.update(mm_per_pt=70.0, slopes=[{"outline_m": [[0, 0], [3.5, 0], [3.5, 7.0]], "pitch_deg": 15.0, "plan_m2": 12.25}])
    index, rows = slopes_read(page)
    assert index == 6 and rows[0]["ring"][2] == pytest.approx((50.0, 100.0))              # on the roof plan, at its own scale
    roof["laid_over_floor_plan"] = True
    index, rows = slopes_read(page)
    assert index == 2 and rows[0]["ring"][2] == pytest.approx((100.0, 200.0))             # on the floor plan it was laid over
    proof = lambda source, sheet: {"height_mm": 600.0, "height_source": source, "height_page_index": sheet, "height_frame_pdf_pts": [1, 2, 3, 4]}
    page["residential_review"]["opening_completeness_audit"] = {"openings": [
        {"opening_id": "w1", "opening_category": "window", "height_evidence": proof("elevation_frame", 4)},
        {"opening_id": "w2", "opening_category": "window", "height_evidence": proof("schedule_tag", 9)}, {"opening_id": "d1", "height_evidence": {"height_mm": 2100.0}}]}
    found = frames_read(page)
    assert set(found) == {4, 9} and found[4][0]["at_plan_scale"] and not found[9][0]["at_plan_scale"]


def test_the_plan_picture_colours_an_opening_as_the_take_off_counted_it():
    from pb_geometry_fixed_wall_pipeline import render_colour_coded_trace_overlay

    box = [20.0, 20.0, 60.0, 40.0]
    result = {"openings": [{"opening_id": "o1", "opening_category": "window", "bounds_pdf_pts": box}], "regions": [], "baseline": {},
              "residential_review": {"unified_nine_trade_takeoff": {"openings": [{"opening_id": "o1", "opening_category": "open_passage", "bounds_pdf_pts": box}]}}}
    with fitz.open() as doc:
        shot = fitz.Pixmap(render_colour_coded_trace_overlay(doc.new_page(width=100, height=60), result))
    red, green, _blue = shot.pixel(80, 60)[:3]
    assert red > 230 and green > 225                                                      # yellow, not orange


def test_rows_loaded_into_the_workspace_come_to_the_quote():
    import sqlite3

    from pb_ordered_review_schedule import replace_ordered_review_rows
    from pb_takeoff_row_contract import COMMERCIAL_FIELDS

    cost = _cost(waste=7.5)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE documents(id INTEGER, workspace_id INTEGER)")
    conn.execute("INSERT INTO documents VALUES(1, 1)")
    conn.execute(f"CREATE TABLE takeoff_rows(id INTEGER PRIMARY KEY, {', '.join(COMMERCIAL_FIELDS)})")
    assert replace_ordered_review_rows(conn, 1, 1, 3, cost, "now") == len([x for x in cost["lines"] if x["quantity"] > 0])
    rows = conn.execute("SELECT quantity, rate_per_unit, notes FROM takeoff_rows").fetchall()
    total = sum((Decimal(str(q)) * Decimal(str(rate))).quantize(Decimal("0.01"), "ROUND_HALF_UP") for q, rate, _n in rows)
    assert total == Decimal(str(cost["subtotal_ex_gst"])).quantize(Decimal("0.01"))
    assert any("Includes waste" in n and "measured" in n for _q, _r, n in rows)
