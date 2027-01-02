"""Which sheet is the floor plan: one drawn beside its elevations is, a cover whose title block was left saying "Floor Plan" is not."""
import fitz
import pytest

from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages


def _grid(page, x, y, n=70, w=150, h=300):
    for k in range(n):
        page.draw_line((x, y + k * h / n), (x + w, y + k * h / n))


def _block(page, title):
    page.insert_text((1040, 800), "DRAWING:", fontsize=8)
    for k, line in enumerate(title):
        page.insert_text((1040, 815 + 12 * k), line, fontsize=12)


def _mixed(doc, *, plan="FLOOR PLAN", rooms=("BED 1", "BATH", "KITCHEN", "LOUNGE"), note=True):
    page = doc.new_page(width=1191, height=842)
    _grid(page, 150, 160)
    for k, r in enumerate(rooms):
        page.insert_text((180, 200 + 60 * k), r, fontsize=8)
    page.insert_text((150, 600), plan, fontsize=18)
    for k, name in enumerate(("EAST ELEVATION", "WEST ELEVATION")):
        _grid(page, 500, 100 + 300 * k, w=350, h=90)
        page.insert_text((560, 240 + 300 * k), name, fontsize=18)
    if note:
        page.insert_text((190, 60), "WESTERN EXTERNAL WALL TO BE FIRE RESISTING CONSTRUCTION IN ACCORDANCE WITH THE CODE", fontsize=8)
    _block(page, ("ANCILLARY -", "FLOOR PLAN &", "ELEVATIONS"))


def _picked(doc):
    doc = fitz.open(stream=doc.tobytes(), filetype="pdf")
    got = classify_source_floor_plan_pages(doc, range(len(doc)), allow_drawn_titles=True)
    return [(d.page_index, d.is_mixed_sheet) for d in got.decisions if d.classification == "floor_plan"]


def test_a_plan_drawn_beside_its_elevations_is_read_and_a_note_over_the_gap_does_not_matter():
    doc = fitz.open()
    _mixed(doc)
    assert _picked(doc) == [(0, True)]


@pytest.mark.parametrize("how", [{"plan": "EXISTING FLOOR PLAN"}, {"rooms": ("BED 1",)}])
def test_the_house_as_it_stands_or_a_plan_without_its_rooms_named_is_not(how):
    doc = fitz.open()
    _mixed(doc, **how)
    assert _picked(doc) == []


def _cover(doc, listed):
    page = doc.new_page(width=1191, height=842)
    for k, name in enumerate(listed):
        page.insert_text((800, 200 + 30 * k), name, fontsize=12)
    _block(page, ("FLOOR PLAN",))


def test_a_cover_that_lists_the_drawings_is_no_floor_plan():
    doc = fitz.open()
    _cover(doc, ["1. COVER PAGE", "2. SITE PLAN", "4. FLOOR PLAN", "5. ELEVATIONS", "9. ANCILLARY DWELLING PLANS"])
    assert _picked(doc) == []
