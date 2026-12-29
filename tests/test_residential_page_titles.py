"""Each page of a set is registered under its own printed title."""
import fitz
import pytest

from pb_residential_cross_sheet_registration import register_residential_drawing_set
from pb_residential_page_titles import kinds_of, register_page_titles


def _set(titles, *, body=()):
    doc = fitz.open()
    for n, title in enumerate(titles):
        page = doc.new_page(width=1190, height=842)
        page.insert_text((40, 60), "NOTES", fontsize=8)
        page.insert_text((40, 80), "REFER TO THE SITE PLAN FOR LEVELS", fontsize=8)
        for y, line in enumerate(title.split("\n") if title else ()):
            page.insert_text((900, 760 + 14 * y), line, fontsize=11)
        page.insert_text((900, 810), f"SHEET A{n:02d}", fontsize=6)
        for at, text, size in body[n] if n < len(body) else ():
            page.insert_text(at, text, fontsize=size)
    return doc


@pytest.mark.parametrize("title,kind", [
    ("PROP. OVERALL SITE PLAN", "site_plan"), ("Landscaping Plan", "landscape_plan"), ("ELEVATIONS SHT.2", "elevation"), ("SECTION 4 SHT.1", "section"),
    ("GROUND FLOOR REFLECTED CEILING PLAN", "reflected_ceiling_plan"), ("FIRST FLOOR ELECTRICAL PLAN", "electrical_plan"), ("Slab Layout", "slab_plan"),
    ("Proposed Plan - Level 1", "floor_plan"), ("Level 1", "floor_plan"), ("Existing / Demo Plan - Ground Floor", "demolition_plan"), ("LANDCSAPE PLAN", "landscape_plan"),
    ("Kitchen Layout", "wet_area_and_joinery"), ("WINDOW & DOOR SCHEDULE", "schedule"), ("INTERNAL ELEVATIONS - AMENITIES", "internal_elevation"),
])
def test_a_title_names_its_kind_of_drawing(title, kind):
    assert kinds_of(title)[0] == kind


def test_a_sheet_of_two_drawings_gives_both_and_an_unknown_name_gives_none():
    assert kinds_of("Sections / Details") == ["section", "detail"]
    assert kinds_of("WAY FINDING") == []


def test_the_place_titles_are_printed_is_learnt_from_the_set():
    got = register_page_titles(_set(["COVER SHEET", "SITE PLAN", "GROUND FLOOR REFLECTED CEILING\nPLAN", "WAY FINDING", "SECTION 4 SHT.2", ""]))
    assert [r["title"] for r in got] == ["COVER SHEET", "SITE PLAN", "GROUND FLOOR REFLECTED CEILING PLAN", "WAY FINDING", "SECTION 4 SHT.2", None]
    assert got[3]["kinds"] == [] and got[3]["basis"] == "title_block"           # its own words, though the app does not know that sort of drawing
    assert got[5]["basis"] == "no_title_found"


def test_a_large_heading_names_a_page_only_when_it_names_a_drawing():
    doc = _set(["", ""], body=[[((300, 500), "ROOF PLAN", 16)], [((300, 500), "THE LANDSCAPE WE LIVE IN", 16)]])
    assert [r["title"] for r in register_page_titles(doc)] == ["ROOF PLAN", None]


def test_a_turned_sheet_reads_the_same():
    doc = _set(["SITE PLAN", "ELEVATIONS", "ROOF PLAN"])
    for page in doc:
        page.set_rotation(90)
    assert [r["kinds"] for r in register_page_titles(doc)] == [["site_plan"], ["elevation"], ["roof_plan"]]


def test_registration_carries_the_title_and_never_makes_a_page_a_measured_floor_plan(tmp_path):
    path = tmp_path / "set.pdf"
    _set(["COVER SHEET", "PROPOSED SITE PLAN", "GROUND LEVEL FLOOR PLAN", "ELEVATIONS SHT.1", "SECTION 1 SHT.2"]).save(path)
    before = [s["classification"] for s in register_residential_drawing_set(path)["sheets"]]
    sheets = register_residential_drawing_set(path)["sheets"]
    assert [s["page_title"] for s in sheets] == ["COVER SHEET", "PROPOSED SITE PLAN", "GROUND LEVEL FLOOR PLAN", "ELEVATIONS SHT.1", "SECTION 1 SHT.2"]
    assert sheets[1]["sheet_role"] == "site_plan" and sheets[3]["sheet_role"] == "elevation" and sheets[4]["sheet_role"] == "section"
    assert [s["classification"] for s in sheets] == before


def test_lettering_drawn_as_a_picture_is_read_at_the_place_the_set_uses(monkeypatch):
    import types

    import pb_residential_candidate_review as review

    words = _set(["SITE PLAN", "ELEVATIONS 1", "GROUND FLOOR PLAN", "SECTION A-A", "ROOF PLAN"])
    doc = fitz.open()
    for page in words:
        new = doc.new_page(width=1190, height=842)
        new.insert_image(new.rect, pixmap=page.get_pixmap(dpi=72))
    names = iter(["SITE PLAN", "ELEVATIONS 1", "GROUND FLOOR PLAN", "SECTION A-A", "ROOF PLAN"])
    asked = []

    def read(image):
        asked.append(image.shape)
        n, high = len(asked), image.shape[0]
        y = (760 / 842 - 0.8) / 0.2 * high if n <= 3 else high / 2.0             # three foot strips, then only the patch round the title
        x = 900 / 1190 * image.shape[1] if n <= 3 else 0.1 / (1.1 - 900 / 1190) * image.shape[1]
        title = next(names)
        wide = 9 * len(title)
        return types.SimpleNamespace(boxes=[[(x, y - 9), (x + wide, y - 9), (x + wide, y + 9), (x, y + 9)]], txts=[title], scores=[0.99])

    monkeypatch.setattr(review, "_height_ocr_engine", lambda: read)
    got = register_page_titles(doc, pictures=True)
    assert [r["title"] for r in got] == ["SITE PLAN", "ELEVATIONS 1", "GROUND FLOOR PLAN", "SECTION A-A", "ROOF PLAN"]
    assert {r["basis"] for r in got} == {"title_block_picture"}
    assert asked[3][0] * asked[3][1] < 0.5 * asked[0][0] * asked[0][1]


def test_the_strip_reading_gives_a_name_and_not_a_note_or_a_bare_word():
    from pb_residential_page_titles import _strip_name, _tidy

    assert [_strip_name(t) for t in ("Drawing title: Site Plan", "LANDSCAPING", "ELEVATIONS 1 OF 2", "WASTE STORAGE AREA")] == ["Site Plan", "LANDSCAPING", "ELEVATIONS 1 OF 2", "WASTE STORAGE AREA"]
    assert not any(_strip_name(t) for t in ("PLAN", "'M' CLASS BENCHING DETAIL (subject to borehole report)", "ALL WORKS SHALL BE TO THE SCHEDULE", "indicate it on the plans and describe it in writing here"))
    assert _tidy("SITE PLAN SITE PLAN") == "SITE PLAN" and _tidy("SITE PLAN 1:200") == "SITE PLAN"
    assert _strip_name("Proposed Eleva Ɵons") == "Proposed Elevations"


def test_titles_running_up_the_edge_are_one_column_with_their_own_words(monkeypatch):
    import pb_residential_page_titles as titles

    up = {0: "FLOOR PLANS", 1: "SITE PLAN", 2: "BUILDING ELEVATIONS"}
    monkeypatch.setattr(titles, "_pictured", lambda page, _read, _part: [(up[page], 0.96, 0.968, 0.8, 0.1), ("SECTION NOTES", 0.94, 0.94, 0.6, 0.006)])
    assert titles._sideways_titles([0, 1, 2], [0, 1, 2], None) == up
    monkeypatch.setattr(titles, "_pictured", lambda page, _read, _part: [("BUILDING PLANS", 0.96, 0.968, 0.8, 0.1)])          # the same on every sheet: the firm's name, not a title
    assert titles._sideways_titles([0, 1, 2], [0, 1, 2], None) == {}
