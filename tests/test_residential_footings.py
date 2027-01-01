"""Footings are counted and sized only from what the set prints, and a missing depth is never made up."""
import math

import fitz
import pytest

from pb_residential_footings import add_footing_rows, footings_listed, footings_said, size_of, volume_of


@pytest.mark.parametrize("says, shape, wide, long, deep", [
    ("\u00d8400 x 400 DEEP", "round", 400, None, 400),
    ("450 DIA BORED PIER 1200 DEEP", "round", 450, None, 1200),
    ("600 x 600 x 300", "pad", 600, 600, 300),
    ("600 SQ x 450 DEEP", "pad", 600, 600, 450),
    ("400\u00d8 REINFORCED CONCRETE PIERS TO DETAIL", "round", 400, None, None),
    ("450 WIDE x 600 DEEP STRIP", "strip", 450, None, 600),
])
def test_sizes_are_read_as_printed(says, shape, wide, long, deep):
    assert size_of(says) == {"shape": shape, "wide": wide, "long": long, "deep": deep}


@pytest.mark.parametrize("says", ["1200 x 400 DEEP", "N12 AT 200 CTS", "90 x 90 x 5 SHS", "REFER ENGINEER"])
def test_what_could_be_two_things_or_is_no_footing_is_left(says):
    assert size_of(says) is None


def _sheet(doc, texts, size=8):
    page = doc.new_page(width=842, height=595)
    for x, y, t in texts:
        page.insert_text((x, y), t, fontsize=size)
    return page


def _schedule(doc, quantity=True):
    rows = [(500, 60, "FOOTING SCHEDULE"), (540, 80, "MARK"), (600, 80, "SIZE"), (540, 96, "F1"), (600, 96, "600 x 600 x 300"), (540, 112, "F2"), (600, 112, "450 DIA 900 DEEP")]
    if quantity:
        rows += [(500, 80, "QTY"), (503, 96, "12"), (505, 112, "3")]
    return _sheet(doc, rows)


def _rows(said, **more):
    out = {}
    add_footing_rows(lambda key, section, item, quantity, unit, trades, **k: out.__setitem__(key, (quantity, unit, k["status"], k["note"])), said, **{"outside_lm": None, "estimate": "E", "measured": "M", **more})
    return out


def test_a_schedule_with_its_quantity_first_gives_numbers_and_concrete():
    doc = fitz.open()
    _schedule(doc)
    rows = _rows(footings_said(doc))
    assert rows["site.footing.f1"][:3] == (12, "No.", "M") and rows["site.footing.f2"][:3] == (3, "No.", "M")
    assert rows["site.footing.concrete"][0] == pytest.approx(12 * 0.6 * 0.6 * 0.3 + 3 * math.pi / 4 * 0.45 ** 2 * 0.9, abs=0.001)


def test_the_same_schedule_reads_on_a_sheet_stored_sideways():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    for x, y, t in [(500, 60, "FOOTING SCHEDULE"), (500, 80, "QTY"), (540, 80, "MARK"), (503, 96, "12"), (540, 96, "F1"), (600, 96, "600 x 600 x 300")]:
        page.insert_text((y, 842 - x), t, fontsize=8, rotate=90)
    page.set_rotation(90)
    (one,) = footings_said(doc)
    assert (one["mark"], one["count"]) == ("F1", 12)


def test_with_no_quantity_the_marks_on_the_fullest_plan_are_counted():
    doc = fitz.open()
    _schedule(doc, quantity=False)
    _sheet(doc, [(100 + 60 * k, 300, "F1") for k in range(5)] + [(100, 400, "F2")])
    _sheet(doc, [(100 + 60 * k, 300, "F1") for k in range(4)])
    rows = _rows(footings_said(doc))
    assert rows["site.footing.f1"][:3] == (5, "No.", "E") and rows["site.footing.concrete"][2] == "E"


def test_a_pier_with_no_printed_depth_is_counted_and_has_no_concrete():
    doc = fitz.open()
    _sheet(doc, [(500, 60, "PF1 - 400 DIA CONCRETE PIERS TO DETAIL")] + [(100 + 50 * k, 300, "PF1") for k in range(8)])
    rows = _rows(footings_said(doc))
    assert rows["site.footing.pf1"][0] == 8 and "depth is not printed" in rows["site.footing.pf1"][3]
    assert "site.footing.concrete" not in rows


def test_one_mark_with_two_sizes_is_left_out():
    doc = fitz.open()
    _sheet(doc, [(500, 60, "FOOTING SCHEDULE"), (540, 96, "F1"), (600, 96, "600 x 600 x 300")])
    _sheet(doc, [(500, 60, "FOOTING SCHEDULE"), (540, 96, "F1"), (600, 96, "900 x 900 x 300")])
    assert footings_said(doc) == []


def _pier(page, x, y, dark):
    page.draw_circle((x, y), 6.4, color=(0, 0, 0), width=0.9)
    if dark:
        page.draw_circle((x, y), 3.8, color=(0, 0, 0), fill=(0, 0, 0))


def _pier_plan(doc):
    page = _sheet(doc, [(60, 40, "SLAB AND FOOTING PLAN"), (560, 330, "LEGEND"), (520, 360, "CONCRETE BORED PIERS REFER DETAILS"), (520, 400, "CONCRETE PIERS NEAR TREES MIN. DEPTH OF 2000")])
    _pier(page, 490, 357, False)
    _pier(page, 490, 397, True)
    for k in range(7):
        _pier(page, 80 + 50 * k, 120, False)
    for k in range(3):
        _pier(page, 80 + 50 * k, 200, True)
    page.draw_curve((300, 200), (303.5, 200), (306.4, 196.5), color=(0, 0, 0))          # a door swing of the same size
    return page


def test_piers_are_told_apart_by_what_the_legend_draws_inside_the_ring():
    doc = fitz.open()
    _pier_plan(doc)
    got = {f["name"]: f["count"] for f in footings_said(doc)}
    assert got == {"CONCRETE BORED PIERS REFER DETAILS": 7, "CONCRETE PIERS NEAR TREES MIN. DEPTH OF 2000": 3}


def test_a_strip_footing_is_as_long_as_the_outside_walls():
    strip = {"mark": "SF1", "size": {"shape": "strip", "wide": 450.0, "long": None, "deep": 600.0}, "count": None, "basis": None, "kind": "strip", "page": 2}
    rows = _rows([strip], outside_lm=40.0)
    assert rows["site.footing.strip"][0] == 40.0 and rows["site.footing.concrete"][0] == pytest.approx(40 * 0.45 * 0.6)
    assert volume_of(strip["size"]) is None and _rows([strip]) == {}


def test_a_set_with_no_floor_plan_still_lists_its_footings(tmp_path):
    doc = fitz.open()
    _schedule(doc)
    doc.save(tmp_path / "engineer.pdf")
    lines = footings_listed(str(tmp_path / "engineer.pdf"), "one")
    assert [(r["Item"], r["Quantity"], r["Status"]) for r in lines][0] == ("F1 footing, 600 x 600 mm, 300 mm deep", 12.0, "Measured")
    assert lines[-1]["Unit"] == "m\u00b3"
