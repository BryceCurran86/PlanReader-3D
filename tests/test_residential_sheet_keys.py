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


def test_a_two_storey_house_has_the_downpipes_of_the_floor_plan_that_shows_most(tmp_path):
    from pb_residential_roof_exterior_costing import extract_and_measure_roof_exterior_envelope

    with fitz.open() as house:
        for marks in ([(100, 100), (200, 100)], [(100, 100), (200, 100), (100, 200), (200, 200)]):
            page = house.new_page()
            for at in marks:
                page.insert_text(at, "DP")
        regions = [{"region_id": "r1", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (100, 0), (100, 80), (0, 80)]}]
        house.save(tmp_path / "house.pdf")
        read = lambda page, storey: extract_and_measure_roof_exterior_envelope(tmp_path / "house.pdf", regions=regions, mm_per_pt=100.0, wall_height_mm=2700.0,
                                                                              floor_plan_page_index=page, storey=storey)["roof_and_drainage"]["downpipe_count"]
        assert read(0, {"level": 0, "storey_above": True, "floor_plans_above": [1]}) == 4
        assert read(1, {"level": 1, "storey_below": True}) == 0, "booked once"
        assert read(0, None) == 2
