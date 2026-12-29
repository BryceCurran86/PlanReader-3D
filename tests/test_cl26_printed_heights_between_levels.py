"""CL26: heights printed between level labels, storey by storey, and never carried to a storey they do not name."""
import fitz
import pytest

from pb_residential_heights_ceilings import extract_floor_and_ceiling_heights

PT = 72.0 / 25.4 / 100.0


def span(pg, x, floor_y, mm, floor, top):
    up = floor_y - mm * PT
    pg.insert_text((x, floor_y), floor, fontsize=6)
    pg.insert_text((x, up), top, fontsize=6)
    pg.insert_text((x - 12, (floor_y + up) / 2 + 7), str(mm), fontsize=6, rotate=90)


def read(path, pages, plan="FLOOR PLAN"):
    with fitz.open() as doc:
        doc.new_page(width=800, height=500).insert_text((50, 50), plan, fontsize=10)
        for draw in pages:
            draw(doc.new_page(width=800, height=500))
        doc.save(path)
    return extract_floor_and_ceiling_heights(path, evidence_page_indices=[], floor_plan_page_index=0)


def test_height_between_floor_and_ceiling_levels(tmp_path):
    got = read(tmp_path / "a.pdf", [lambda p: span(p, 200, 300, 2740, "G.F. LEVEL", "G.F.C. LEVEL")])
    assert (got.ceiling_height_mm, got.ceiling_height_basis) == (2740.0, "size_drawn_between_floor_and_ceiling_levels")


def test_each_storey_gets_its_own_height_and_an_untitled_plan_gets_none(tmp_path):
    def section(p):
        span(p, 200, 200, 2450, "GFL 100.00", "CL")
        span(p, 200, 280, 2500, "LFL 97.20", "CL")
        span(p, 600, 200, 2450, "GFL 100.00", "CL")
        span(p, 600, 280, 2500, "LFL 97.20", "CL")
    heights = [read(tmp_path / f"{i}.pdf", [section], plan).ceiling_height_mm
               for i, plan in enumerate(("GROUND FLOOR PLAN 1:100", "LOWER FLOOR PLAN 1:100", "FLOOR PLAN"))]
    assert heights == [2450.0, 2500.0, None]


def test_plate_and_joinery_lines_are_not_swapped(tmp_path):
    def elevation(p):
        span(p, 200, 300, 2740, "FSL", "TP")
        p.insert_text((200, 300 - 2400 * PT), "JL", fontsize=6)
        p.insert_text((176, 300 - 1200 * PT + 7), "2400", fontsize=6, rotate=90)
    got = read(tmp_path / "p.pdf", [elevation])
    assert (got.plate_height_mm, got.joinery_head_height_mm) == (2740.0, 2400.0)


@pytest.mark.parametrize("note,ceiling,plate", [
    ("CEILING 2700MM HIGH", 2700.0, None),
    ("PITCHING HEIGHT(S) 2745mm", 2745.0, 2745.0),
    ("DOOR 2100MM HIGH", None, None),
    ("CEILING R6.0 BATTS 2700", None, None),
])
def test_printed_notes(tmp_path, note, ceiling, plate):
    got = read(tmp_path / "n.pdf", [lambda p: p.insert_text((50, 50), note, fontsize=8)])
    assert (got.ceiling_height_mm, got.plate_height_mm) == (ceiling, plate)


def test_a_plan_linked_to_its_elevations_takes_its_own_storeys_height_not_the_one_printed_most(tmp_path):
    path = tmp_path / "e.pdf"
    with fitz.open() as doc:
        for title in ("GROUND FLOOR PLAN 1:100", "FIRST FLOOR PLAN 1:100"):
            doc.new_page(width=800, height=500).insert_text((50, 50), title, fontsize=10)
        elevation = doc.new_page(width=800, height=500)
        for x in (100, 300, 500):
            span(elevation, x, 200, 2430, "FFL 62.713", "FCL")
        for x in (100, 300):
            span(elevation, x, 320, 3150, "FFL 59.313", "FCL")
        doc.save(path)
    got = [extract_floor_and_ceiling_heights(path, evidence_page_indices=[2], floor_plan_page_index=i).ceiling_height_mm for i in (0, 1)]
    assert got == [3150.0, 2430.0]
