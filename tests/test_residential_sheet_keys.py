"""What a legend or a list of abbreviations explains is not counted as a thing on the plan."""
import fitz

from pb_residential_roof_exterior_costing import _count_downpipes
from pb_residential_services import lettered_services


def _doc(words, rotation=0):
    doc = fitz.open()
    page = doc.new_page(width=1190, height=842)
    for x, y, text in words:
        page.insert_text((x, y), text, fontsize=8)
    page.set_rotation(rotation)
    return doc


KEY = [(20, 400, "ABBREVIATIONS"), (20, 420, "DP"), (60, 420, "DOWNPIPE"), (20, 435, "RWT"), (60, 435, "RAINWATER TANK")]


def test_downpipes_are_counted_by_every_way_of_writing_the_label_and_not_from_the_key():
    doc = _doc(KEY + [(300, 100, "DP"), (500, 100, "DP,"), (600, 300, "D.P. & SPREADER"), (300, 500, "SUMP TO D.P."), (20, 60, "CONNECT EVERY DP TO THE RAINWATER TANK BELOW"), (700, 500, "D.P.C."), (700, 600, "LOT 4 DP 123456"), (700, 620, "D.P. 123456"), (700, 640, "LOT / SECTION / DP:")])
    assert _count_downpipes(doc, [0]) == (4, 0)


def test_a_tank_in_the_key_is_not_a_tank_on_the_site():
    assert lettered_services(_doc(KEY), 0, [], [0]) == {}
    assert lettered_services(_doc(KEY + [(500, 420, "RWT")]), 0, [], [0])["rainwater_tank"]["count"] == 1
