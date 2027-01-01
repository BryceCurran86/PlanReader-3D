"""A wall or fence is measured along its own name only where nothing else could be meant."""
import fitz
import pytest

from pb_residential_outside_works import _lines
from pb_residential_site_lengths import lengths_on_site, scale_of_sheet

MM = 100 * 25.4 / 72.0


def _page(texts, lines=(), size=(1190.55, 841.89)):
    page = fitz.open().new_page(width=size[0], height=size[1])
    for x, y, t in texts:
        page.insert_text((x, y), t, fontsize=7)
    for a, b in lines:
        page.draw_line(a, b, color=(0, 0, 0), width=0.3)
    return page


def _got(page, kind):
    return lengths_on_site(page, _lines(page), MM)[kind] if kind in lengths_on_site(page, _lines(page), MM) else None


WALL = [((200, 300), (480, 300)), ((200, 305.4), (480, 305.4))]


@pytest.mark.parametrize("texts, scale", [
    (["SCALE 1:200 @ A3", "SCALE 1:100 @ A1"], 200),
    (["Scale at A1 1:250", "Scale at A3 1:500"], 500),
    (["1:200", "MINIMUM 1:100 FALL"], 200),
    (["1:200", "1:100"], None),
    (["1:200 @ A2", "1:100 @ A1"], None),
])
def test_the_scale_is_the_one_for_the_paper_the_sheet_is_on(texts, scale):
    page = _page([(60, 40 + 20 * k, t) for k, t in enumerate(texts)])
    assert scale_of_sheet(page, _lines(page)) == scale


def test_a_retaining_wall_drawn_as_two_lines_beside_its_name():
    got = _got(_page([(260, 296, "190 block retaining wall")], WALL), "retaining")
    assert got["basis"] == "name" and got["length_lm"] == pytest.approx(280 * MM / 1000, abs=0.1)


def test_a_new_fence_drawn_as_one_line():
    got = _got(_page([(260, 296, "NEW FENCE 1800 HIGH")], WALL[:1]), "fence")
    assert got["basis"] == "name" and got["length_lm"] == pytest.approx(280 * MM / 1000, abs=0.1)


@pytest.mark.parametrize("kind, texts, lines", [
    ("retaining", [(260, 296, "RETAINING WALL")], WALL[:1]),                                                    # one line could be anything
    ("retaining", [(260, 296, "EXISTING RETAINING WALL")], WALL),
    ("retaining", [(260, 296, "RETAINING WALL"), (60, 500, "RETAINING WALL INSTALLED AS PART OF SUBDIVISION WORKS")], WALL),
    ("fence", [(260, 296, "TIMBER FENCE")], WALL[:1]),                                                          # not said to be new
    ("fence", [(260, 296, "SEDIMENT FENCE 600 HIGH")], WALL[:1]),
    ("fence", [(260, 296, "NEW GATE TO MATCH NEW FENCE")], WALL[:1]),
    ("fence", [(260, 288, "NEW GATE TO MATCH"), (260, 296, "NEW FENCING")], WALL[:1]),
    ("fence", [(260, 296, "FENCE 1.8M HIGH"), (60, 60, "DETAIL AND CONTOUR SURVEY")], WALL[:1]),
    ("fence", [(260, 308, "NEW FENCE 1800 HIGH"), (400, 299, "9 878")], WALL[:1]),                               # a dimension line
    ("fence", [(260, 296, "NEW FENCE 1800 HIGH")], WALL[:1] + [((480, 300), (560, 320))]),                       # it bends and runs on
])
def test_what_is_not_certain_stays_unmeasured(kind, texts, lines):
    got = _got(_page(texts, lines), kind)
    assert not got or not got["length_lm"]
