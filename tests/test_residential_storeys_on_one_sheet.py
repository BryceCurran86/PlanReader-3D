"""Two storeys drawn beside each other on one sheet are one house: one slab, one roof, and one floor over the other in 3D."""
import pytest
from shapely.geometry import box

from pb_residential_storeys_on_one_sheet import each_storey, standing_over, storeys_on_this_sheet

MM = 35.277778


def _ring(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _room(rid, name, *at):
    return {"region_id": rid, "display_name": name, "role": "named_region", "polygon_pdf_pts": _ring(*at)}


def _sheet(left=("GARAGE", "BED 2"), right=("LIVING / KITCHEN", "BED 1"), upper=(500, 100, 750, 400), well=True):
    x0, y0, x1, y1 = upper
    mid = (x0 + x1) / 2
    return {"page_index": 4, "status": "CANDIDATE", "mm_per_pt": MM,
            "regions": [_room("a", left[0], 100, 100, 225, 400), _room("b", left[1], 225, 100, 350, 400),
                        _room("c", right[0], x0, y0, mid, y1), _room("d", right[1], mid, y0, x1, y1)],
            "openings": [{"opening_id": "door-001", "bounds_pdf_pts": [150, 98, 175, 102]}, {"opening_id": "door-002", "bounds_pdf_pts": [550, 98, 575, 102]}],
            "structural_wall_segments_pdf_pts": [{"start": [100, 100], "end": [350, 100]}, {"start": [x0, y0], "end": [x1, y0]}],
            "stair_wells": [{"bbox_pdf_pts": [300, 200, 330, 300]}, {"bbox_pdf_pts": [x0 + 200, 200, x0 + 230, 300]}] if well else [],
            "ocr_words": [],
            "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": _ring(100, 100, 350, 400), "other_outer_rings_pdf_pts": [_ring(*upper)]}}


def test_the_floor_with_the_garage_is_the_lower_one_and_the_other_stands_on_it():
    told = storeys_on_this_sheet(_sheet())
    assert (told["lower"], told["upper"], told["told_by"]) == (0, 1, "garage")
    assert told["shift_upper_to_lower_pts"] == pytest.approx([-400, 0], abs=4)


def test_titles_under_the_plans_say_which_is_lower():
    words = [(100, 420, 150, 432, "UPPER"), (155, 420, 200, 432, "FLOOR"), (205, 420, 240, 432, "PLAN"),
             (500, 420, 550, 432, "LOWER"), (555, 420, 600, 432, "FLOOR"), (605, 420, 640, 432, "PLAN")]
    told = storeys_on_this_sheet(_sheet(left=("BED 1", "BED 2")), words)
    assert (told["lower"], told["told_by"]) == (1, "titles")


def test_two_homes_side_by_side_and_a_shed_are_not_storeys():
    assert storeys_on_this_sheet(_sheet(left=("GARAGE / KITCHEN", "BED 2"))) is None
    assert storeys_on_this_sheet(_sheet(well=False)) is None
    assert storeys_on_this_sheet(_sheet(left=("BED 3", "BED 2"))) is None
    assert storeys_on_this_sheet(_sheet(right=("STAIR / STORE", "ROOM"), upper=(500, 100, 1500, 160), well=False)) is None


def test_each_storey_keeps_only_what_is_drawn_on_it():
    page = _sheet()
    page["storeys_on_this_sheet"] = storeys_on_this_sheet(page)
    lower, upper = each_storey(page)
    assert [r["region_id"] for r in lower["regions"]] == ["a", "b"] and [r["region_id"] for r in upper["regions"]] == ["c", "d"]
    assert [o["opening_id"] for o in upper["openings"]] == ["door-002"]
    assert len(lower["structural_wall_segments_pdf_pts"]) == len(upper["structural_wall_segments_pdf_pts"]) == 1
    assert len(lower["stair_wells"]) == len(upper["stair_wells"]) == 1
    assert (lower["storey_standing"]["level"], upper["storey_standing"]["level"]) == (0, 1)
    assert len(page["regions"]) == 4
    assert each_storey(_sheet()) == [_sheet()]


def test_one_slab_and_one_roof():
    page = _sheet()
    page["storeys_on_this_sheet"] = storeys_on_this_sheet(page)
    lower, upper = standing_over(page, box(100, 100, 350, 400).union(box(500, 100, 750, 400)))
    assert lower.area == pytest.approx(75000) and lower.union(upper).area == pytest.approx(75000, rel=0.02)
    assert standing_over(_sheet(), box(0, 0, 1, 1)) is None
