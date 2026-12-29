"""Lengths of retaining walls and fences on a site plan."""
import fitz
import pytest

from pb_residential_outside_works import add_outside_rows, built_lengths

MM = 200 * 25.4 / 72          # one point on a 1:200 sheet


def _sheet(*texts):
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    for x, y, t in (*texts, (20, 580, "SCALE 1:200")):
        page.insert_text((x, y), t, fontsize=8)
    return doc, page


def _hatched(page, x0, y0, x1, y1):
    """A strip of short strokes, the way a stone wall is drawn."""
    x = x0
    while x < x1:
        for y in (y0, (y0 + y1) / 2, y1):
            page.draw_line((x, y), (min(x + 1.2, x1), y), width=0.3)
        page.draw_line((x, y0), (x, y1), width=0.3)
        x += 1.5


def test_a_length_printed_on_its_dimension_counts_when_drawn_that_long():
    doc, page = _sheet((192, 98, "14111"), (192, 109, "FENCE"), (192, 298, "9000"), (192, 309, "FENCE"))
    for y in (100, 300):
        page.draw_line((95, y), (305, y), width=0.3)
        for x in (100, 300):
            page.draw_line((x - 3, y + 3), (x + 3, y - 3), width=0.3)
    assert built_lengths(doc, [0])["fence"] == {"length_lm": pytest.approx(14.11, abs=0.01), "runs": 1, "basis": "printed", "existing_lm": 0.0, "page": 1}


def test_a_layer_named_for_the_wall_is_traced_and_a_wall_already_there_is_kept_apart():
    doc, page = _sheet((110, 90, "NEW RETAINING WALL"), (110, 390, "EXISTING RETAINING WALL"))
    mine, other = doc.add_ocg("Structure_RetainingWall"), doc.add_ocg("Silt fence")
    page.draw_rect((100, 100, 300, 103), width=0.3, oc=mine)
    page.draw_rect((100, 400, 200, 403), width=0.3, oc=mine)
    page.draw_line((100, 200), (300, 200), width=0.3, oc=other)
    got = built_lengths(doc, [0])
    assert set(got) == {"retaining"} and got["retaining"]["basis"] == "layer"
    assert got["retaining"]["length_lm"] == pytest.approx(200 * MM / 1000, abs=0.15)
    assert got["retaining"]["existing_lm"] == pytest.approx(100 * MM / 1000, abs=0.15)


def test_a_wall_drawn_like_the_legend_sample_is_traced():
    doc, page = _sheet((640, 103, "rock retaining wall"))
    _hatched(page, 590, 97, 620, 103)
    _hatched(page, 100, 300, 260, 306)
    page.draw_line((100, 450), (300, 450), width=0.3)
    got = built_lengths(doc, [0])["retaining"]
    assert got["basis"] == "legend" and got["runs"] == 1
    assert got["length_lm"] == pytest.approx(160 * MM / 1000, rel=0.03)


def test_nothing_is_said_without_one_scale_or_from_a_name_alone():
    doc, page = _sheet((110, 90, "RETAINING WALL"), (110, 190, "FENCE"))
    page.draw_line((100, 100), (300, 100), width=0.3)
    assert built_lengths(doc, [0]) == {}
    page.draw_rect((100, 200, 300, 203), width=0.3, oc=doc.add_ocg("Fence"))
    assert set(built_lengths(doc, [0])) == {"fence"}
    page.insert_text((20, 560), "1:100", fontsize=8)
    assert built_lengths(doc, [0]) == {}


def test_two_sheets_of_the_same_fence_are_not_added_up_and_the_row_says_how():
    doc, page = _sheet()
    fence = doc.add_ocg("Fence")
    page.draw_rect((100, 200, 300, 203), width=0.3, oc=fence)
    again = doc.new_page(width=800, height=600)
    again.insert_text((20, 580), "SCALE 1:200", fontsize=8)
    again.draw_rect((100, 200, 300, 203), width=0.3, oc=fence)
    got = built_lengths(doc, [0, 1])
    assert got["fence"]["page"] == 1 and got["fence"]["length_lm"] == pytest.approx(14.1, abs=0.2)
    rows = []
    add_outside_rows(lambda key, group, name, quantity, unit, trades, **k: rows.append((key, quantity, unit, trades, k["status"])), [], {}, {"outside_works": {"lengths": got}},
                     openings=[], outer_wall={}, estimate="E", measured="M", review="R", stands_on_a_storey=False)
    assert rows == [("site.fence_length", got["fence"]["length_lm"], "lm", ("Fencing",), "E")]
