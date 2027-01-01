"""Windows drawn in the wall's own pen with their size printed beside them, and garage doors drawn open in dashes."""
import pytest

from pb_residential_ingestion_suite import _foot_of_a_turned_sheet
from pb_residential_sized_openings import garage_doors_drawn_open, glass_in_solid_walls, openings_by_their_size_code, size_codes, without_what_is_read

MM = 50.0


def _h(level, lo, hi):
    return (0.5, 0, level, lo, hi, 0)


def _v(level, lo, hi):
    return (0.5, 1, level, lo, hi, 0)


def _word(text, x, y, wide=16.0, high=5.0):
    return (x - wide / 2, y - high / 2, x + wide / 2, y + high / 2, text)


# an outside wall 250 mm thick whose faces run on through a window 1,810 wide: two lines across it and a frame between them
WALL = [_h(100.0, 0, 200), _h(105.0, 0, 200)]
WINDOW = [_v(50.0, 100.0, 105.0), _v(86.2, 100.0, 105.0), _h(102.0, 51.0, 85.2)]


def test_a_window_in_the_walls_own_pen_is_found_by_its_printed_size():
    got = openings_by_their_size_code(WALL + WINDOW, [_word("A12-181", 68, 92)], mm_per_pt=MM)
    assert [(o["opening_category"], o["width_mm"], o["height_mm"], o["label"]) for o in got] == [("window", 1810.0, 1200.0, "A12-181")]
    assert got[0]["bounds_pdf_pts"] == [50.0, 100.0, 86.2, 105.0]


def test_the_size_alone_or_the_lines_alone_prove_nothing():
    assert not openings_by_their_size_code(WALL + WINDOW, [], mm_per_pt=MM)
    assert not openings_by_their_size_code(WALL + WINDOW, [_word("A12-241", 68, 92)], mm_per_pt=MM)           # another size
    assert not openings_by_their_size_code(WALL + WINDOW, [_word("A12-181", 68, 60)], mm_per_pt=MM)           # printed well away
    assert not openings_by_their_size_code(WALL + WINDOW[:2], [_word("A12-181", 68, 92)], mm_per_pt=MM)       # no frame drawn


@pytest.mark.parametrize("text", ["A02-01", "A36-04", "F06-421 Above", "DA02-001", "A00-120", "13650"])
def test_a_sheet_number_or_a_light_above_is_no_size(text):
    assert not size_codes([_word(text, 50, 50)])


def test_a_light_above_a_door_with_the_word_beside_it_is_left_out():
    assert not size_codes([_word("F06-421", 50, 50), _word("Above", 62, 50, wide=7)])


def test_a_sliding_door_code_and_heights_that_look_alike():
    got = size_codes([_word("SD36-361", 50, 50), _word("S036-361", 150, 50), _word("A35-181", 250, 50), _word("A36-181", 350, 50), _word("A27-181", 450, 50)])
    assert [c["category"] for c in got] == ["sliding_door", "sliding_door", "window", "window", "window"]
    assert [c["height_mm"] for c in got] == [3600.0, 3600.0, 3600.0, 3600.0, 2700.0]


def _garage(dashes=True):
    row = [(105.0 + k * 9.0, 110.0 + k * 9.0) for k in range(5)]
    sides = [_v(x, lo, hi) for x in (40.0, 140.0) for lo, hi in (row if dashes else [(105.0, 150.0)])]
    return WALL + [_v(40.0, 100.0, 105.0), _v(140.0, 100.0, 105.0)] + sides


def test_a_garage_door_drawn_open_in_dashes():
    got = garage_doors_drawn_open(_garage(), [_word("Garage", 90, 200)], mm_per_pt=MM)
    assert [(o["opening_category"], o["gap_width_mm"]) for o in got] == [("garage_door", 5000.0)]


def test_no_garage_door_without_the_dashes_or_the_garage():
    assert not garage_doors_drawn_open(_garage(dashes=False), [_word("Garage", 90, 200)], mm_per_pt=MM)
    assert not garage_doors_drawn_open(_garage(), [_word("Living", 90, 200)], mm_per_pt=MM)
    assert not garage_doors_drawn_open(_garage(), [_word("Garage", 90, 60)], mm_per_pt=MM)       # the dashes run the other way: a roof over


def test_a_window_read_before_takes_its_size_and_is_not_counted_again():
    found = openings_by_their_size_code(WALL + WINDOW, [_word("A12-181", 68, 92)], mm_per_pt=MM)
    before = {"opening_category": "window", "bounds_pdf_pts": [50.0, 100.0, 86.0, 105.0], "gap_width_mm": 1800.0}
    assert without_what_is_read(found, [before]) == [] and before["height_mm"] == 1200.0
    door = {"opening_category": "door", "bounds_pdf_pts": [50.0, 100.0, 66.0, 105.0], "gap_width_mm": 800.0}
    assert without_what_is_read(found, [door]) == [] and "height_mm" not in door


def test_the_title_block_is_at_the_foot_of_the_sheet_whichever_way_it_was_turned():
    assert _foot_of_a_turned_sheet(90, 1100, 1150, 1191) and not _foot_of_a_turned_sheet(90, 20, 60, 1191)
    assert _foot_of_a_turned_sheet(270, 20, 60, 1191) and not _foot_of_a_turned_sheet(270, 1100, 1150, 1191)


def _solid(x0, y0, x1, y1):
    return {"type": "f", "fill": (0.0, 0.0, 0.0), "rect": (x0, y0, x1, y1), "items": [("l", (x0, y0), (x1, y1)), ("l", (x1, y1), (x1, y0))]}


SOLID = [_solid(0, 100, 50, 104), _solid(98, 100, 200, 104)]
JAMBS = [_v(50.0, 100.0, 104.0), _v(98.0, 100.0, 104.0)]


def test_a_window_where_a_solid_wall_stops_and_starts_again():
    got = glass_in_solid_walls([*JAMBS, _h(102.0, 51, 97)], SOLID, mm_per_pt=MM)
    assert [(o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in got] == [("window", 2400.0, 200.0)]


def test_two_panes_past_each_other_are_a_sliding_door_and_units_side_by_side_stay_apart():
    got = glass_in_solid_walls([*JAMBS, _h(101.5, 51, 76), _h(102.5, 73, 97)], SOLID, mm_per_pt=MM)
    assert [o["opening_category"] for o in got] == ["sliding_door"]
    got = glass_in_solid_walls([*JAMBS, _v(73, 100, 104), _v(75, 100, 104), _h(102.0, 51, 72), _h(102.0, 76, 97)], SOLID, mm_per_pt=MM)
    assert [o["opening_category"] for o in got] == ["window", "window"]


def test_a_gap_without_glass_or_jambs_is_no_window():
    assert not glass_in_solid_walls(JAMBS, SOLID, mm_per_pt=MM)
    assert not glass_in_solid_walls([_h(102.0, 51, 97)], SOLID, mm_per_pt=MM)


def test_a_roller_door_by_its_code():
    got = openings_by_their_size_code([_h(100.0, 0, 200), _h(105.0, 0, 200), _v(40.0, 100.0, 105.0), _v(100.0, 100.0, 105.0)], [_word("RD35-30", 70, 92)], mm_per_pt=MM)
    assert [(o["opening_category"], o["height_mm"], o["width_mm"]) for o in got] == [("garage_door", 3500.0, 3000.0)]


def _sizes(*pairs):
    return [{"axis": axis, "level_pt": 300.0 + n, "from_pt": a, "to_pt": b, "mm_per_pt": MM} for n, (axis, a, b) in enumerate(pairs)]


def test_the_outline_goes_out_to_the_outer_face_only_where_the_printed_sizes_prove_it():
    from pb_residential_brick_skin import wall_out_to_its_brick
    ring = [(4, 4), (196, 4), (196, 96), (4, 96), (4, 4)]
    walls = [_solid(0, 0, 200, 4), _solid(0, 96, 200, 100), _solid(0, 4, 4, 96), _solid(196, 4, 200, 96)]
    inner = {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}
    got = wall_out_to_its_brick(inner, walls, _sizes(("h", 4, 196), ("h", 0, 200), ("v", 4, 96), ("v", 0, 100)), mm_per_pt=MM)
    assert got["footprint_area_m2"] == 50.0 and got["carried_out_to_the_outer_face_mm"] == [200]
    assert "carried_out_to_the_outer_face_mm" not in wall_out_to_its_brick(inner, walls, _sizes(("h", 4, 196), ("v", 4, 96)), mm_per_pt=MM)


def test_glass_up_to_the_corner_of_the_building():
    post = _solid(98, 100, 102, 104)
    segs = [_v(50.0, 100.0, 104.0), _v(98.0, 100.0, 104.0), _h(102.0, 51, 97)]
    assert [o["gap_width_mm"] for o in glass_in_solid_walls(segs, [SOLID[0], post], mm_per_pt=MM)] == [2400.0]
    assert not glass_in_solid_walls(segs, SOLID[:1], mm_per_pt=MM)                       # a balustrade, out to a light post or the rail of some steps
    assert not glass_in_solid_walls([_v(70.0, 100.0, 104.0), _v(98.0, 100.0, 104.0), _h(102.0, 71, 97)], [SOLID[0], post], mm_per_pt=MM)      # not against the wall
    stub = [_solid(40, 100, 50, 104), post]
    assert not glass_in_solid_walls(segs, stub, mm_per_pt=MM)            # a stub of wall: a sliding door's pocket, or a rail at a stair


def test_a_size_read_close_up_counts_only_at_a_window_that_wide():
    from types import SimpleNamespace

    import fitz

    from pb_residential_tags_close_up import sizes_read_close_up
    page = fitz.open().new_page(width=300, height=300)
    row = glass_in_solid_walls([*JAMBS, _h(102.0, 51, 97)], SOLID, mm_per_pt=MM)
    engine = lambda text: lambda _img: SimpleNamespace(txts=(text,), scores=(0.97,), boxes=None)
    assert [w[4] for w in sizes_read_close_up(page, row, engine("A24-241"), mm_per_pt=MM)] == ["A24-241"]
    assert not sizes_read_close_up(page, row, engine("A24-361"), mm_per_pt=MM)
    assert not sizes_read_close_up(page, [dict(row[0], label="W1")], engine("A24-241"), mm_per_pt=MM)


def test_a_sliding_door_by_its_code_and_its_two_panels():
    segs = [_h(100.0, 0, 200), _h(104.0, 0, 200), *JAMBS, _h(101.5, 51, 76), _h(102.5, 73, 97)]
    got = openings_by_their_size_code(segs, [_word("SD21-240", 74, 92)], mm_per_pt=MM)
    assert [(o["opening_category"], o["height_mm"]) for o in got] == [("sliding_door", 2100.0)]
    assert not openings_by_their_size_code([*segs[:-1], _h(102.5, 85, 97)], [_word("SD21-240", 74, 92)], mm_per_pt=MM)       # they never meet
