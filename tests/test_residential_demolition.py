"""Walls to take out, read from the sheets that draw them in red."""
import fitz
import pytest

from pb_residential_demolition import add_demolition, demolition_of_the_set, is_demolition_plan

M = 72.0 / 25.4 * 10.0          # one metre at 1:100
RED, PINK = (1, 0, 0), (1, 0.75, 0.75)


def _doc(title="DEMOLITION PLAN", scale="1 : 100", red=True):
    doc = fitz.open()
    page = doc.new_page(width=1191, height=842)
    at = lambda x, y, w, h: fitz.Rect(400 + x * M, 200 + y * M, 400 + (x + w) * M, 200 + (y + h) * M)
    fill = PINK if red else (0.8, 0.8, 0.8)
    page.draw_rect(at(0, 0, 6, 0.11), color=None, fill=fill)                       # a 6 m wall and a 3 m wall come out
    page.draw_rect(at(0, 3, 0.11, 3), color=None, fill=fill)
    page.draw_rect(at(2, 2, 1.4, 1.9), color=None, fill=fill)                      # a bed
    page.draw_line(at(1, 5, 0, 0).tl, at(4, 5, 0, 0).tl, color=RED, width=0.4)     # a door leaf
    page.draw_rect(fitz.Rect(20, 240, 50, 243), color=None, fill=fill)             # the legend, far from the building
    page.insert_text((500, 760), title, fontsize=14)
    page.insert_text((500, 780), scale, fontsize=9)
    return doc


def test_only_the_walls_filled_in_red_are_measured():
    found = demolition_of_the_set(_doc())
    assert [f["page_index"] for f in found] == [0]
    assert found[0]["walls_lm"] == pytest.approx(9.0, abs=0.15) and found[0]["pieces"] == 2


def test_a_sheet_that_does_not_show_them_in_red_or_covers_the_site_is_named_but_not_measured():
    for doc in (_doc(red=False), _doc(scale="1 : 500"), _doc(scale="NTS"), _doc(scale="1 : 100 @ A1")):
        assert [f["walls_lm"] for f in demolition_of_the_set(doc)] == [None]


def test_a_note_or_a_list_naming_the_plan_is_not_the_plan():
    assert demolition_of_the_set(_doc(title="FLOOR PLAN")) == []
    assert not is_demolition_plan("COVER SHEET", ["DEMOLITION PLAN", "SITE PLAN"])
    assert not is_demolition_plan("DEMOLITION MANAGEMENT PLAN", [])
    assert is_demolition_plan("PLAN", ["DEMOLITION", "PLAN"])


def test_it_is_listed_once_and_held_when_it_cannot_be_measured():
    schedule = {"rows": [{"key": "slab", "section": "Slab", "status": "Measured"}], "rows_needing_review": 0}
    add_demolition(schedule, [])
    assert len(schedule["rows"]) == 1
    add_demolition(schedule, [{"page_index": 4, "walls_lm": 9.0}])
    add_demolition(schedule, [{"page_index": 4, "walls_lm": 9.0}])
    assert [(r["key"], r.get("quantity")) for r in schedule["rows"]] == [("slab", None), ("demolition_walls", 9.0)]
    held = {"rows": [], "rows_needing_review": 0}
    add_demolition(held, [{"page_index": 4, "walls_lm": 9.0}, {"page_index": 6, "walls_lm": None}])
    assert (held["rows"][0]["quantity"], held["rows"][0]["status"], held["rows_needing_review"]) == (None, "Needs review", 1)
