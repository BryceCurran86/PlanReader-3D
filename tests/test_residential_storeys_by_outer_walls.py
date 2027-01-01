"""Storeys stacked by their outer walls where no stair shows how they stand on each other."""
import pytest

from pb_residential_storey_footprints import storey_rank, storeys_by_their_outer_walls

MM = 100.0


def level(i, ring, mm=MM):
    return {"status": "CANDIDATE", "page_index": i, "mm_per_pt": mm, "regions": [{}], "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}}


GROUND = [[0, 0], [150, 0], [150, 60], [100, 60], [100, 100], [0, 100]]
UPPER = [[0, 0], [100, 0], [100, 100], [0, 100]]
slid = lambda ring, x, y=0: [[a + x, b + y] for a, b in ring]
TITLES = {0: "GROUND FLOOR PLAN", 1: "FIRST FLOOR PLAN"}


def test_an_upper_floor_at_the_same_place_on_its_sheet_stands_on_the_lower_one():
    out = storeys_by_their_outer_walls([level(1, UPPER), level(0, GROUND)], TITLES)
    assert (out[0]["level"], out[1]["level"]) == (0, 1) and out[1]["storey_below"] and not out[0]["storey_below"]
    assert out[0]["outline_above"].area == pytest.approx(10000)


def test_a_floor_of_the_same_walls_drawn_elsewhere_on_its_sheet_is_slid_back():
    out = storeys_by_their_outer_walls([level(0, GROUND), level(1, slid(GROUND, 40, 25))], TITLES)
    assert out[0]["outline_above"].bounds == pytest.approx((0, 0, 150, 100), abs=0.7)
    assert out[1]["shift_to_lowest_pts"] == pytest.approx((-40, -25), abs=0.7)


def test_nothing_is_stacked_without_clear_proof():
    wide = [[0, 0], [300, 0], [300, 100], [0, 100]]
    for pages, titles in (
        ([level(0, GROUND), level(1, slid([[0, 0], [70, 0], [70, 70], [0, 70]], 37, 21))], TITLES),                       # few shared walls, and not at the same place
        ([level(0, UPPER), level(1, GROUND)], TITLES),                                    # hangs out over the lower one
        ([level(0, GROUND), level(1, GROUND)], {0: "TYPE A", 1: "TYPE B"}),                # two homes, not two storeys
        ([level(0, GROUND), level(1, GROUND)], {0: "GROUND FLOOR", 1: "GROUND FLOOR"}),
        ([level(0, GROUND), level(1, GROUND)], {0: "GROUND FLOOR", 1: "LEVEL 4"}),         # the floors between were not read
        ([level(0, GROUND), level(1, GROUND, 50.0)], TITLES),
        ([level(0, wide), level(1, slid([[0, 0], [100, 0], [100, 100], [0, 100]], 170))], TITLES),     # fits at either end
    ):
        assert storeys_by_their_outer_walls(pages, titles) == {}


def test_a_first_floor_that_is_the_lowest_one_read_has_no_slab_and_a_repeat_sheet_is_left_out():
    pages = [level(4, UPPER), level(5, UPPER), level(9, UPPER)]
    titles = {4: "FIRST FLOOR PLAN", 5: "SECOND FLOOR PLAN", 9: "SECOND FLOOR"}
    assert storeys_by_their_outer_walls(pages, titles) == {}
    out = storeys_by_their_outer_walls(pages, titles, drawn_twice=(9,))
    assert set(out) == {4, 5} and out[4]["storey_below"]


@pytest.mark.parametrize("title, rank", [("GROUND FLOOR PLAN", 0), ("LOWER GROUND FLOOR PLAN", -0.5), ("BASEMENT PLAN", -1), ("Basement 2", -2), ("LEVEL 4 PLAN", 4), ("THIRD FLOOR", 3), ("Floor Plan - Upper", 1),
                                         ("LEVEL 1, 2 & 3 PLAN", None), ("Level 5-6 (Typical) GA Plan", None), ("FLOOR PLAN", None), ("GROUND AND FIRST FLOOR", None), (None, None)])
def test_only_a_title_naming_one_storey_ranks_it(title, rank):
    assert storey_rank(title) == rank


def test_a_ground_floor_stands_on_the_basement_below_it():
    out = storeys_by_their_outer_walls([level(2, GROUND), level(3, GROUND), level(4, UPPER)], {2: "BASEMENT PLAN", 3: "GROUND FLOOR -", 4: "FIRST FLOOR PLAN"})
    assert [out[i]["level"] for i in (2, 3, 4)] == [0, 1, 2]


def test_a_basement_with_no_traced_outline_does_not_stop_the_floors_above_being_stacked():
    basement = {**level(2, GROUND), "exterior_wall_envelope": {"status": "ABSTAINED"}}
    out = storeys_by_their_outer_walls([basement, level(3, GROUND), level(4, UPPER)], {2: "BASEMENT PLAN", 3: "GROUND FLOOR", 4: "FIRST FLOOR PLAN"})
    assert set(out) == {3, 4} and out[3]["storey_below"] and out[3]["storey_above"] and not out[4]["storey_above"]
    middle = {**level(3, GROUND), "exterior_wall_envelope": {"status": "ABSTAINED"}}
    assert storeys_by_their_outer_walls([level(2, GROUND), middle, level(4, UPPER)], {2: "BASEMENT PLAN", 3: "GROUND FLOOR", 4: "FIRST FLOOR PLAN"}) == {}


def test_a_basement_under_a_floor_that_did_not_close_is_not_a_building_of_its_own():
    middle = {**level(3, GROUND), "exterior_wall_envelope": {"status": "ABSTAINED"}}
    out = storeys_by_their_outer_walls([level(2, GROUND), middle, level(4, UPPER), level(5, UPPER)],
                                       {2: "BASEMENT PLAN", 3: "GROUND FLOOR", 4: "FIRST FLOOR PLAN", 5: "SECOND FLOOR PLAN"})
    assert [(out[i]["storey_below"], out[i]["storey_above"]) for i in (2, 3, 4, 5)] == [(False, True), (True, True), (True, True), (True, False)]
    assert [out[i]["level"] for i in (2, 3, 4, 5)] == [0, 1, 2, 3]
    assert out[2]["outline_above"] is None and out[4]["outline_above"] is not None


def test_a_roof_terrace_that_did_not_close_does_not_stop_the_floors_under_it_being_stacked():
    terrace = {**level(6, UPPER), "exterior_wall_envelope": {"status": "ABSTAINED"}}
    titles = {3: "GROUND FLOOR PLAN", 4: "FIRST FLOOR PLAN", 6: "ROOF TERRACE PLAN"}
    out = storeys_by_their_outer_walls([level(3, GROUND), level(4, UPPER), terrace], titles)
    assert [out[i]["level"] for i in (3, 4, 6)] == [0, 1, 2]
    assert not out[3]["storey_below"] and out[3]["outline_above"] is not None
    assert out[4]["storey_above"] and out[4]["outline_above"] is None                      # what the terrace covers is not known
    assert out[6]["storey_below"] and not out[6]["storey_above"]
    # one floor and a terrace: nothing shows the two sheets are one building
    assert storeys_by_their_outer_walls([level(4, UPPER), terrace], {4: "GROUND FLOOR PLAN", 6: "ROOF TERRACE PLAN"}) == {}


def test_a_roof_under_a_floor_that_was_not_traced_is_never_settled():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    def roof(basis):
        rows = build_takeoff_schedule({"roof_and_exterior": {"roof_and_drainage": {"status": "MEASURED", "roof_outline_basis": basis,
                                                                                    "sloped_main_roof_sheeting_area_m2": 80.0, "gutter_lm": 30.0}}})["rows"]
        return {r["key"]: (r["status"], r["note"]) for r in rows if r["section"] == "Roof"}

    held, settled = roof("storey_above_not_traced"), roof("outer_wall_line")
    assert held["roof"][0] == held["gutter"][0] == "Needs review" and "was not traced" in held["roof"][1]
    assert settled["roof"][0] == "Measured"


def test_a_basement_reaching_past_the_floor_above_has_no_gutters_there():
    out = storeys_by_their_outer_walls([level(2, GROUND), level(3, GROUND), level(4, UPPER)], {2: "BASEMENT PLAN", 3: "GROUND FLOOR PLAN", 4: "FIRST FLOOR PLAN"})
    assert out[2].get("under_ground") and not out[3].get("under_ground") and not out[4].get("under_ground")


def test_a_roof_that_cannot_be_measured_is_listed_for_review_but_a_basement_lists_none():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    rows = lambda basis: {r["key"]: r for r in build_takeoff_schedule({"roof_and_exterior": {"roof_and_drainage": {"roof_outline_basis": basis}}})["rows"]}
    held = rows("storey_above_not_traced")["roof"]
    assert held["quantity"] is None and held["status"] == "Needs review" and "was not traced" in held["note"]
    assert "roof" not in rows("under_ground")


def test_level_numbers_in_words_and_a_floor_that_was_not_read_between():
    from pb_residential_storey_footprints import storey_span, storeys_by_their_outer_walls

    assert storey_span("LEVEL ONE PLAN") == (1.0, 1.0) and storey_span("Level Five Plan") == (5.0, 5.0)
    ring = [[100, 100], [500, 100], [500, 300], [400, 300], [400, 400], [100, 400]]
    page = lambda i: {"page_index": i, "status": "CANDIDATE", "mm_per_pt": 35.28, "regions": [{"role": "named_region", "display_name": "BED", "polygon_pdf_pts": ring}],
                      "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}}
    got = storeys_by_their_outer_walls([page(i) for i in range(3)], {0: "LEVEL ONE PLAN", 1: "LEVEL TWO PLAN", 2: "LEVEL FIVE PLAN"})
    assert got[0]["storey_above"] and got[0]["outline_above"] is not None
    assert got[1]["storey_above"] and got[1]["outline_above"] is None           # the floor over it was not read, so its roof is held
    assert got[2]["storey_below"] and not got[2]["storey_above"]


def test_two_plans_on_one_sheet_stand_apart_as_their_titles_do():
    from shapely.geometry import Polygon, box

    from pb_residential_storey_footprints import _HOME_RE, place_by_titles, sheet_storey_title

    lower = box(100, 100, 400, 400)
    upper = Polygon([(900, 100), (1150, 100), (1150, 340), (900, 340)])
    assert place_by_titles(lower, upper, 35.28, (120.0, 500.0), (920.0, 500.0)) == (-800.0, 0.0)
    assert place_by_titles(lower, upper, 35.28, (120.0, 500.0), (920.0, 520.0)) is None                       # not on one line
    away = Polygon([(930, 130), (1150, 130), (1150, 340), (930, 340)])
    assert place_by_titles(lower, away, 35.28, (120.0, 500.0), (920.0, 500.0)) is None                        # no wall stands over a wall
    assert place_by_titles(lower, away, 35.28, (120.0, 500.0), (920.0, 500.0), layout_known=True) == (-800.0, 0.0)
    assert sheet_storey_title(["First Floor Plan (Units 1-4)"]) == "First Floor Plan"
    assert [m.group() for m in _HOME_RE.finditer("Ground Floor Plan (Units 1-4)")] == ["Units 1-4"] and not _HOME_RE.search("Ground Floor Units")


def test_a_stair_drawn_on_both_floors_shows_how_they_stand():
    import numpy as np
    from shapely.geometry import box

    from pb_residential_storey_footprints import place_by_stair_treads

    treads = lambda x, y, n: np.array([(x, y + 7.0 * k, x + 28.0, y + 7.0 * k) for k in range(n)])
    lower, upper, well = box(100, 100, 300, 400), box(420, 150, 600, 330), box(500, 200, 530, 300)
    odd = np.array([(470.0, 100.0, 505.0, 100.0)])
    got = place_by_stair_treads(lower, upper, 35.28, treads(181, 180, 14), np.concatenate([treads(501, 201, 14), odd]), [well])
    assert got is not None and abs(got[0] + 320.0) < 1.0 and abs(got[1] + 21.0) < 1.0
    assert place_by_stair_treads(lower, upper, 35.28, treads(181, 180, 5), treads(501, 201, 14), [well]) is None      # cut short below: it may slide along
    assert place_by_stair_treads(lower, upper, 35.28, np.empty((0, 4)), treads(501, 201, 14), [well]) is None


def test_the_storey_above_drawn_on_the_ground_plan_picks_the_place_the_treads_leave_open():
    import numpy as np
    from shapely.geometry import box

    from pb_residential_storey_footprints import place_by_stair_treads

    treads = lambda x, y, n: np.array([(x, y + 7.0 * k, x + 28.0, y + 7.0 * k) for k in range(n)])
    lower, upper, well = box(100, 100, 300, 400), box(420, 150, 600, 330), box(500, 200, 530, 300)
    above = np.array([(100.0, 129.0, 280.0, 129.0), (100.0, 309.0, 280.0, 309.0), (100.0, 129.0, 100.0, 309.0), (280.0, 129.0, 280.0, 309.0)])
    some = treads(181, 180, 6)
    assert place_by_stair_treads(lower, upper, 35.28, some, treads(501, 201, 14), [well]) is None
    got = place_by_stair_treads(lower, upper, 35.28, np.concatenate([some, above]), treads(501, 201, 14), [well])
    assert got is not None and abs(got[0] + 320.0) < 1.0 and abs(got[1] + 21.0) < 1.0


def test_level_one_is_the_ground_where_no_sheet_speaks_of_a_floor_under_it():
    from pb_residential_storey_footprints import names_a_floor_under_level_one

    pages, titles = [level(1, GROUND), level(2, UPPER)], {1: "Floor Plan Level 1", 2: "Floor Plan Level 2"}
    below = lambda says: storeys_by_their_outer_walls(pages, titles, level_one_is_the_ground=lambda: not names_a_floor_under_level_one(says))[1]["storey_below"]
    assert below(["Storage FFL above natural ground level"]) is False
    assert below(["GROUND FLOOR PLAN"]) and below(["Basement carpark"])
    assert storeys_by_their_outer_walls(pages, titles)[1]["storey_below"]


def test_a_title_printed_on_two_lines_names_its_storey():
    from pb_residential_storey_footprints import sheet_storey_title, storey_span

    assert storey_span(sheet_storey_title(["A02-01", "FLOOR PLAN", "GROUND FLOOR", "1:100"])) == (0, 0)
    assert storey_span(sheet_storey_title(["FLOOR PLAN", "BASE.ENT FLOOR"])) == (-1, -1)
    assert sheet_storey_title(["FLOOR PLAN", "1:100", "FIRST FLOOR AREA 90 m2"]) is None
