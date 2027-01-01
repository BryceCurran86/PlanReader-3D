"""Which floor plans stand on each other, and which are a building each."""
from shapely.geometry import Polygon, box

from pb_residential_storey_footprints import place_by_lifts, stand_on_the_ground_alone

MM = 20.0


def plan(i, w, h, stairs=(), traced=True):
    ring = [[0, 0], [w, 0], [w, h], [0, h]]
    return {"page_index": i, "mm_per_pt": MM, "status": "CANDIDATE", "stair_wells": list(stairs), "regions": [{"polygon_pdf_pts": ring}],
            "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring} if traced else {"status": "ABSTAINED"}}


def test_two_buildings_of_other_sizes_with_no_stair_stand_on_the_ground():
    assert stand_on_the_ground_alone([plan(1, 400, 300), plan(2, 900, 500)], {1: "FLOOR PLAN", 2: "FLOOR PLAN"}) == {1, 2}


def test_plans_that_may_be_floors_of_one_house_stay_held():
    two = [plan(1, 400, 300), plan(2, 900, 500)]
    assert stand_on_the_ground_alone(two, {1: "FLOOR PLAN", 2: "FLOOR PLAN\nSTAIR"}) == {1}
    assert stand_on_the_ground_alone(two, {1: "FLOOR PLAN", 2: "FIRST FLOOR PLAN"}) == set()
    assert stand_on_the_ground_alone(two, {1: "FLOOR PLAN", 2: "nothing read"}) == set()
    assert stand_on_the_ground_alone(two, {1: "EXISTING FLOOR PLAN", 2: "PROPOSED FLOOR PLAN"}) == set()
    assert stand_on_the_ground_alone([plan(1, 400, 300), plan(2, 410, 305)], {1: "FLOOR PLAN", 2: "FLOOR PLAN"}) == set()


def test_a_shed_beside_a_house_with_its_own_lower_and_upper_floor():
    pages = [plan(1, 900, 500), plan(2, 700, 500), plan(3, 300, 200)]
    assert stand_on_the_ground_alone(pages, {1: "LOWER FLOOR PLAN", 2: "UPPER FLOOR PLAN", 3: "FLOOR PLAN"}) == {3}


def test_lifts_off_an_open_walkway_between_the_wings_line_the_floors_up():
    lower = box(0, 0, 200, 600).union(box(400, 0, 600, 600)).union(box(0, 0, 600, 150))
    upper = Polygon([(x + 30, y + 10) for x, y in lower.exterior.coords])
    step = place_by_lifts(lower, upper, MM, [(300, 300), (300, 450)], [(330, 310), (330, 460)], over_the_ground=True)
    assert step == (-30, -10)
    assert place_by_lifts(lower, upper, MM, [(900, 300)], [(330, 310)], over_the_ground=True) is None      # the word is in the legend


def test_a_bare_floor_plan_beside_the_plan_of_upstairs_is_the_ground_floor():
    from pb_residential_storey_footprints import titles_read_together
    found = titles_read_together({6: ["GROUND FLOOR PLAN", "LOFT FLOOR PLAN"], 7: ["Upstairs Floor Plan"], 8: ["Floor Plan", "Stairs"]}, {6: None, 7: None, 8: None})
    assert found == {7: "Upstairs Floor Plan", 8: "GROUND FLOOR PLAN"}
    assert titles_read_together({1: ["Floor Plan"], 2: ["Floor Plan"]}, {1: None, 2: None}) == {1: None, 2: None}


def test_a_floor_set_back_from_the_one_below_is_placed_by_its_walls_only_as_a_last_resort():
    from pb_residential_storey_footprints import place_on
    lower = Polygon([(101, 86), (0, 86), (0, 276), (516, 276), (516, 209), (519, 209), (519, 86), (348, 86), (348, 0), (101, 0)])
    upper = Polygon([(121, 8), (121, 96), (20, 96), (20, 286), (288, 286), (288, 262), (389, 262), (389, 117), (288, 117), (288, 8)])
    assert place_on(lower, upper, 35.3) is None
    dx, dy = place_on(lower, upper, 35.3, last_resort=True)
    assert abs(dx + 20) <= 3 and abs(dy + 10) <= 3
    assert place_on(box(0, 0, 500, 500), box(20, 20, 120, 120), 35.3, last_resort=True) is None                     # fits any corner
