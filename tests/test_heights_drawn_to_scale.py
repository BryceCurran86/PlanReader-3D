"""A section that names its floor and ceiling lines but prints no height is measured at its one printed scale."""
import fitz

from pb_residential_heights_ceilings import extract_floor_and_ceiling_heights, read_heights_drawn_to_scale

PT = 72.0 / 25.4 / 100.0


def section(height=2700, ceiling_off=2.0, scale="SCALE 1:100", plan="GROUND FLOOR PLAN"):
    doc = fitz.open()
    doc.new_page(width=600, height=400).insert_text((50, 50), plan, fontsize=8)
    page = doc.new_page(width=600, height=400)
    for name, y, off in (("FFL", 300.0, 2.0), ("FCL", 300.0 - height * PT, ceiling_off)):
        page.insert_text((40, y - off), name, fontsize=8)
        page.draw_line((40, y), (400, y), width=0.5)
    page.insert_text((200, 380), scale, fontsize=8)
    return doc


def heights(doc):
    return [h["value_mm"] for h in read_heights_drawn_to_scale(doc[1])]


def test_named_lines_are_measured():
    assert heights(section()) == [2700]
    assert heights(section(height=2440)) == [2440]


def test_nothing_is_guessed():
    assert heights(section(scale="SCALE 1:100 1:50")) == []          # which scale is not sure
    assert heights(section(scale="NTS")) == []
    assert heights(section(ceiling_off=9.0)) == []                   # the name stands off its line another way


def test_a_size_on_the_floor_line_under_the_next_floor():
    doc = section(height=9000)
    page = doc[1]
    for name, y in (("FFL 56.250", 250.0), ("FFL 58.900", 250.0 - 2650 * PT)):
        page.insert_text((300, y - 2), name, fontsize=6)
    for value, middle in ((2400, 1200), (1500, 750)):
        page.insert_text((280, 250.0 - middle * PT + 8), str(value), fontsize=7, rotate=90)
    assert heights(doc) == [2400]


def test_used_only_when_no_height_is_printed(tmp_path):
    for plan, expected in (("GROUND FLOOR PLAN", (2700.0, "floor_and_ceiling_lines_measured_on_the_drawing")),
                           ("GROUND FLOOR PLAN CH 2400", (2400.0, "ceiling_height_printed_in_the_rooms_of_this_plan"))):
        path = tmp_path / "set.pdf"
        section(plan=plan).save(path)
        got = extract_floor_and_ceiling_heights(path, floor_plan_page_index=0)
        assert (got.ceiling_height_mm, got.ceiling_height_basis) == expected
