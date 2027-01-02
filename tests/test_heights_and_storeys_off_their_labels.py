"""Heights and storey names the sheets print in less usual places."""
from types import SimpleNamespace

import fitz

from pb_residential_heights_ceilings import ceiling_height_lettered_as_lines, read_named_level_heights
from pb_residential_storey_footprints import sheet_storey_title, storey_span


def _elevation(size: str, *, at_y: float = 104.0):
    """Floor and ceiling levels 2,400 mm apart whose labels were nudged off their lines, and a size on the far side of the drawing."""
    doc = fitz.open()
    page = doc.new_page(width=800, height=400)
    for name, level, y in (("D1 - UFCL", "36.51", 73), ("D1 - UFFL", "34.11", 134)):
        page.insert_text((44, y), name, fontsize=8)
        page.insert_text((60, y + 9), level, fontsize=8)
    page.insert_text((516, at_y + 9), size, fontsize=8, rotate=90)
    return page


def test_printed_levels_take_the_size_drawn_across_the_sheet_when_it_is_the_same():
    assert [(h["value_mm"], h["storey"]) for h in read_named_level_heights(_elevation("2400"))] == [(2400, "U")]


def test_another_size_or_another_place_proves_nothing():
    assert read_named_level_heights(_elevation("2700")) == []
    assert read_named_level_heights(_elevation("2400", at_y=300.0)) == []


class _Reader:
    def __init__(self, *readings):
        self.readings = readings

    def __call__(self, _image):
        box = lambda x, y: [(x, y), (x + 40, y), (x + 40, y + 20), (x, y + 20)]
        rows = [(t, box(100, 100 + 200 * k + 22 * n)) for k, v in enumerate(self.readings) for n, t in enumerate(("Ceiling Height", v))]
        return SimpleNamespace(txts=[t for t, _ in rows], boxes=[b for _, b in rows])


def _set(tmp_path, *titles):
    doc = fitz.open()
    for t in titles:
        doc.new_page().insert_text((50, 50), t)
    path = tmp_path / "set.pdf"
    doc.save(path)
    return path


def test_a_height_lettered_in_lines_is_read_off_the_elevations(tmp_path):
    assert ceiling_height_lettered_as_lines(_set(tmp_path, "FLOOR PLAN", "SECTION A"), _Reader("2700", "2700")) == (2700.0, (1,))


def test_readings_that_differ_or_an_upper_storey_give_no_height(tmp_path):
    assert ceiling_height_lettered_as_lines(_set(tmp_path, "SECTION A"), _Reader("2700", "2400"))[0] is None
    assert ceiling_height_lettered_as_lines(_set(tmp_path, "SECTION A FIRST FLOOR"), _Reader("2700", "2700"))[0] is None
    assert ceiling_height_lettered_as_lines(_set(tmp_path, "FLOOR PLAN"), _Reader("2700", "2700"))[0] is None
    assert ceiling_height_lettered_as_lines(_set(tmp_path, "SECTION A"), None)[0] is None


def test_a_sheet_may_name_its_storey_after_floor_plan():
    assert storey_span(sheet_storey_title(["Floor Plan Level 1"])) == (1.0, 1.0)
    assert storey_span(sheet_storey_title(["Floor Plan - Ground Floor"])) == (0.0, 0.0)
    assert sheet_storey_title(["Floor Plan Level 1", "Floor Plan Level 2"]) is None
    assert sheet_storey_title(["Floor plan level 1 to match existing"]) is None
