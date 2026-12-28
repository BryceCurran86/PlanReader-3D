import fitz
from shapely.affinity import translate
from shapely.geometry import box

import pb_geometry_fixed_wall_pipeline as pipeline
from pb_residential_storey_footprints import (
    may_be_storeys_of_one_building,
    other_versions,
    place_by_lifts,
    plans_by_home,
    sheet_home,
)

MM = 35.28


def _ring(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _plan(i, ring):
    return {"page_index": i, "status": "CANDIDATE", "mm_per_pt": MM, "regions": [{"display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": ring}],
            "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}}


def _set(*sheets):
    doc = fitz.open()
    for texts in sheets:
        page = doc.new_page(width=900, height=700)
        for x, y, size, text in texts:
            page.insert_text((x, y), text, fontsize=size)
    return doc.tobytes()


def test_a_lift_shows_where_a_floor_stands():
    lower, upper = box(0, 0, 400, 300), box(50, 60, 300, 250)          # no shared wall
    moved = translate(upper, 500, 20)
    step = place_by_lifts(lower, moved, MM, [(100, 100)], [(600, 120)], over_the_ground=True)
    assert step == (-500, -20)
    assert place_by_lifts(lower, moved, MM, [], [(600, 120)], over_the_ground=True) is None


def test_two_lifts_that_fit_two_ways_show_nothing():
    lower, upper = box(0, 0, 400, 300), box(50, 60, 300, 250)
    assert place_by_lifts(lower, upper, MM, [(100, 100), (120, 200)], [(100, 100)], over_the_ground=True) is None


def test_the_title_names_the_dwelling_and_the_area_table_does_not():
    lines = [(14.0, "DWELLING 2 - PROPOSED UPPER FLOOR PLAN"), (7.0, "DWELLING 1 - LOWER FLOOR"), (7.0, "DWELLING 2 - UPPER FLOOR")]
    assert sheet_home(lines) == "DWELLING 2"
    assert sheet_home([(7.0, "DWELLING 1 - LOWER FLOOR"), (7.0, "DWELLING 2 - UPPER FLOOR")]) is None
    assert plans_by_home({3: "DWELLING 1", 4: "DWELLING 2", 5: "DWELLING 2"}) == [[3], [4, 5]]
    assert plans_by_home({3: "DWELLING 1", 4: None}) == [[3, 4]]


def test_an_alternative_plan_is_not_a_second_house():
    found = other_versions({1: [(10.0, "Floor Plan")], 13: [(10.0, "Alt Floor Plan - 2")]})
    assert found == {13: {"page_index": 1, "reason": "another_version"}}
    assert other_versions({1: [(10.0, "Option 1 Floor Plan")], 2: [(10.0, "Option 2 Floor Plan")]}) == {}
    assert not may_be_storeys_of_one_building([None])


def test_two_dwellings_each_stand_on_their_own_ground():
    ring, up = _ring(100, 100, 500, 400), _ring(100, 100, 400, 400)
    title = lambda n, s: [(100, 600, 14, f"DWELLING {n} - {s} FLOOR PLAN"), (600, 600, 7, "DWELLING 1 - LOWER FLOOR"), (600, 620, 7, "DWELLING 2 - LOWER FLOOR"), (200, 200, 6, "LIFT")]
    payload = _set(title(1, "GROUND"), title(1, "FIRST"), title(2, "GROUND"), title(2, "FIRST"))
    got = pipeline.storeys_of_the_set([_plan(0, ring), _plan(1, up), _plan(2, ring), _plan(3, up)], {}, payload)
    assert [got[i]["storey_below"] for i in range(4)] == [False, True, False, True]
    assert [got[i]["building"] for i in range(4)] == [0, 0, 2, 2]
    assert all(got[i]["storeys_in_building"] == 2 for i in range(4))


def test_a_basement_lined_up_by_its_stairs_is_under_the_ground():
    def floor(i, ring, mark):
        well = {"bbox_pdf_pts": [200, 200, 260, 300], "width_mm": 2100, "depth_mm": 3500, "directions": [mark], "tread_lines": [9, 9], "going_mm": 250, "floor_is_open": mark == "DN"}
        return {**_plan(i, ring), "stair_wells": [well]}
    payload = _set([(100, 600, 14, "BASEMENT FLOOR PLAN")], [(100, 600, 14, "GROUND FLOOR PLAN")])
    got = pipeline.storeys_of_the_set([floor(0, _ring(100, 100, 600, 400), "UP"), floor(1, _ring(100, 100, 500, 400), "DN")], {}, payload)
    assert got[0]["storey_above"] and got[0].get("under_ground") and not got[1].get("under_ground")
    assert "stacked_by" not in got[0]          # placed by the stair, not by the walls
