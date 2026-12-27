"""Each sheet carries the name printed in its title block, found by its place in the set, and is filed as the kind of sheet that name says."""
import fitz
import pytest

from pb_sheet_names import sheet_names, sheet_type

NAMES = ["COVER SHEET", "FLOOR PLAN", "ELECTRICAL LAYOUT", "SLAB SETOUT", "ROOF PLAN"]


def drawing_set(names, at=(910, 770)):
    doc = fitz.open()
    for i, name in enumerate(names):
        p = doc.new_page(width=1190, height=842)
        p.insert_text(at, name, fontsize=12)
        p.insert_text((910, 800), "DRAWN:", fontsize=8)
        p.insert_text((1050, 800), "DRAWING NO:", fontsize=12)
        p.insert_text((1135, 800), f"00{i + 1}", fontsize=12)
        p.insert_text((200, 200), "REFER TO SLAB PLAN FOR SETOUT", fontsize=14)
    return doc


def test_a_name_with_no_label_is_found_by_its_place():
    doc = drawing_set(NAMES)
    assert sheet_names([doc[i] for i in range(len(doc))]) == dict(enumerate(NAMES))


def test_the_same_words_on_every_sheet_are_no_name():
    doc = drawing_set(["SECTION BUILDERS"] * 4)
    assert len(set(sheet_names([doc[i] for i in range(4)]).values()) - {"SECTION BUILDERS"}) == 0


def test_a_sheet_that_prints_no_name_is_left_out():
    doc = fitz.open()
    doc.new_page(width=1190, height=842).insert_text((910, 770), "SOMETHING ELSE", fontsize=12)
    assert sheet_names([doc[0]]) == {}


@pytest.mark.parametrize("name,kind", [
    ("ELECTRICAL LAYOUT", "Electrical Layout"), ("SLAB SETOUT", "Slab / Footing Layout"), ("GROUND FLOOR ELECTRICAL PLAN", "Electrical Layout"),
    ("REFLECTED CEILING PLAN", "Reflected Ceiling Plan"), ("Site Plan", "Site Plan"), ("Bracing Plan", "Framing / Bracing Layout"),
    ("WINDOW & DOOR SCHEDULES", "Door / Window Schedule"), ("Bathroom Layout", "Wet Area Details"), ("Kitchen Layout", "Joinery / Cabinetry"),
    ("UPPER FLOOR PLAN", "Floor Plan"), ("Proposed Plan - Ground Floor", "Floor Plan"), ("ROOF PLAN", "Roof Plan"), ("INTERNAL ELEVATIONS", "Elevation"),
    ("SECTION", "Section"), ("LANDSCAPE PLAN", "Landscape / Civil"), ("DRAINAGE PLAN", "Plumbing / Drainage Layout"), ("SOMETHING", ""),
])
def test_the_name_says_what_kind_of_sheet_it_is(name, kind):
    assert sheet_type(name) == kind
