"""A garage whose solid walls leave wide bays nothing names: the bays are its doors, and a large garage with one is a room."""
import fitz

from pb_residential_garage_doors import garage_bays, garages_named, without_the_garage_below
from pb_residential_room_cells import wall_cells

MM = 35.0
k = lambda v: v / MM


def solid(x0, y0, x1, y1):
    r = fitz.Rect(*(k(v) for v in (x0, y0, x1, y1)))
    return {"type": "fs", "color": (0, 0, 0), "fill": (0, 0, 0), "width": 0.5, "rect": r, "items": [("re", r, 1)]}


def word(text, x, y):
    return (k(x), k(y), k(x) + 6 * len(text), k(y) + 8, text, 0, 0, 0)


# 16 x 11 m inside, two 3.4 m bays in the bottom wall with a pier between them
WALLS = [solid(0, 0, 16200, 100), solid(0, 0, 100, 11200), solid(16100, 0, 16200, 11200), solid(0, 11100, 4000, 11200), solid(7400, 11100, 8000, 11200), solid(11400, 11100, 16200, 11200)]
WORDS = [word("GARAGE", 7000, 5000), word("FLOOR", 2000, 14000), (k(2000) + 32, k(14000), k(2000) + 60, k(14000) + 8, "PLAN", 0, 0, 1)]


def test_bays_between_solid_lengths_of_wall_are_the_garage_doors():
    got = garage_bays(WALLS, WORDS, mm_per_pt=MM)
    assert [round(o["gap_width_mm"]) for o in got] == [3400, 3400] and {o["opening_category"] for o in got} == {"garage_door"}


def test_no_bays_without_the_garage_named_or_with_a_door_already_read_or_on_a_storey_above():
    assert garage_bays(WALLS, WORDS[1:], mm_per_pt=MM) == []
    note = [(*WORDS[0][:4], "GARAGE", 0, 0, 0), (WORDS[0][2] + 3, WORDS[0][1], WORDS[0][2] + 30, WORDS[0][3], "ENTRY", 0, 0, 1)]
    assert garages_named(note) == []
    door = {"opening_category": "garage_door", "bounds_pdf_pts": [k(4000), k(11100), k(7400), k(11200)]}
    assert garage_bays(WALLS, WORDS, mm_per_pt=MM, taken=[door]) == []
    above = [WORDS[0], word("MEZZANINE", 2000, 14000), (k(2000) + 57, k(14000), k(2000) + 85, k(14000) + 8, "PLAN", 0, 0, 1)]
    assert garage_bays(WALLS, above, mm_per_pt=MM) == []


def test_a_bay_through_both_skins_of_a_wall_is_one_door():
    outer = [solid(0, 11250, 4000, 11350), solid(7400, 11250, 8000, 11350), solid(11400, 11250, 16200, 11350)]
    got = garage_bays([*WALLS, *outer], WORDS, mm_per_pt=MM)
    assert [(round(o["gap_width_mm"]), round(o["wall_thickness_mm"])) for o in got] == [(3400, 250), (3400, 250)]


def test_bays_are_left_to_the_doors_drawn_raised_and_do_not_choose_the_reading():
    from pb_residential_doors_at_solid_ends import read_from_the_gaps

    def leaf(x0, x1):
        c = [(k(x0), k(11100)), (k(x1), k(11100)), (k(x1), k(8900)), (k(x0), k(8900))]
        return {"type": "s", "color": (0, 0, 0), "width": 0.2, "dashes": "[] 0", "rect": (*c[3], *c[1]), "items": [("l", a, b) for a, b in zip(c, [*c[1:], c[0]])]}

    bays = garage_bays(WALLS, WORDS, mm_per_pt=MM)
    assert garage_bays([*WALLS, leaf(4000, 7400), leaf(8000, 11400)], WORDS, mm_per_pt=MM) == []
    assert read_from_the_gaps({"openings": [{"detector": "wall_band_gap"}, *bays]}) == 1


def test_a_garage_larger_than_any_room_counts_when_a_garage_door_is_in_its_wall():
    from shapely.geometry import box

    walls = [box(*w["rect"]) for w in WALLS]
    bays = garage_bays(WALLS, WORDS, mm_per_pt=MM)
    names = [("GARAGE", k(7300), k(5100))]
    area = lambda cells: [round(c.area * (MM / 1000) ** 2) for c in cells]
    assert 176 in area(wall_cells(WALLS, bays, mm_per_pt=MM, wall_stroke_pt=0.5, solid_walls=walls, names=names))
    assert 176 not in area(wall_cells(WALLS, bays, mm_per_pt=MM, wall_stroke_pt=0.5, solid_walls=walls, names=[("RETAIL", k(7300), k(5100))]))


def test_the_garage_doors_seen_from_the_storey_above_are_left_to_the_ground_floor():
    home = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [k(6000), 0], [k(6000), k(6000)], [0, k(6000)]]}
    names = [("BED 1", k(3000), k(3000)), ("GARAGE", k(14000), k(3000))]
    own, below = ({"opening_id": n, "bounds_pdf_pts": [k(x), k(1000), k(x + 100), k(1900)]} for n, x in (("own", 5900), ("below", 20000)))
    above = [word("MEZZANINE", 2000, 14000), (k(2000) + 57, k(14000), k(2000) + 85, k(14000) + 8, "PLAN", 0, 0, 1)]
    left = lambda words: [o["opening_id"] for o in without_the_garage_below([own, below], home, names, words, mm_per_pt=MM)]
    assert left(above) == ["own"]
    assert left(WORDS) == ["own", "below"]
