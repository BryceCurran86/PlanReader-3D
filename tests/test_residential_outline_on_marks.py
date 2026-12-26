"""The outside wall is held against the plan's own dimension marks."""
from pb_residential_outline_on_marks import outline_on_the_marks

RING = [[100, 100], [300, 100], [300, 200], [100, 200]]      # 10 m x 5 m at 50 mm to the point


def size(axis, a, b, level=80.0):
    return {"axis": axis, "from_pt": a, "to_pt": b, "level_pt": level}


def test_one_overall_size_in_each_direction():
    assert outline_on_the_marks(RING, [size("h", 100, 300), size("v", 100.5, 200)], mm_per_pt=50.0) == {"h": True, "v": True}


def test_sizes_end_to_end_on_one_line_add_up():
    run = [size("h", 100, 180), size("h", 180.4, 182), size("h", 182, 300)]
    assert outline_on_the_marks(RING, run, mm_per_pt=50.0)["h"]
    assert not outline_on_the_marks(RING, run[:1] + run[2:], mm_per_pt=50.0)["h"]          # a size is missing between them


def test_sizes_on_different_lines_are_not_added():
    assert not outline_on_the_marks(RING, [size("h", 100, 180, 80), size("h", 180, 300, 60)], mm_per_pt=50.0)["h"]


def test_part_of_the_house_is_not_on_the_marks():
    part = [[100, 100], [220, 100], [220, 200], [100, 200]]
    assert not outline_on_the_marks(part, [size("h", 100, 300)], mm_per_pt=50.0)["h"]


def test_nothing_traced_or_nothing_printed():
    assert outline_on_the_marks(None, [], mm_per_pt=50.0) == {"h": False, "v": False}
    assert outline_on_the_marks(RING, [], mm_per_pt=50.0) == {"h": False, "v": False}


HOUSE = {"status": "CANDIDATE", "outer_ring_pdf_pts": RING + [RING[0]], "perimeter_m": 30.0}
TANK = [[150, 60], [200, 60], [200, 100], [150, 100]]
WITH_TANK = {"status": "CANDIDATE", "perimeter_m": 34.0,
             "outer_ring_pdf_pts": [[100, 100], [150, 100], [150, 60], [200, 60], [200, 100], [300, 100], [300, 200], [100, 200], [100, 100]]}
SIZES = [dict(size("h", 100, 300), mm_per_pt=50.0), dict(size("v", 100, 200), mm_per_pt=50.0)]
BED = {"role": "named_region", "display_name": "BED 1", "polygon_pdf_pts": [[105, 105], [200, 105], [200, 195], [105, 195]]}
PAD = {"role": "unlabelled", "display_name": "Unlabelled region 2", "polygon_pdf_pts": TANK}


def settle(now, alone, regions, sizes=SIZES):
    from pb_residential_outline_on_marks import outside_wall_by_the_marks
    return outside_wall_by_the_marks(now, lambda: alone, regions, sizes, mm_per_pt=50.0)


def test_a_tank_against_the_house_is_left_outside():
    wall, rooms = settle(WITH_TANK, HOUSE, [BED, PAD])
    assert wall["perimeter_m"] == 30.0 and wall["traced_before_the_rooms"] and rooms == [BED]


def test_a_wall_already_on_the_marks_stays():
    wall, rooms = settle(HOUSE, WITH_TANK, [BED, PAD])
    assert wall["perimeter_m"] == 30.0 and "traced_before_the_rooms" not in wall and rooms == [BED, PAD]


def test_a_named_room_is_never_left_outside():
    wall, rooms = settle(WITH_TANK, HOUSE, [BED, dict(PAD, role="named_region", display_name="LAUNDRY")])
    assert wall["perimeter_m"] == 34.0 and len(rooms) == 2


def test_no_marks_no_change():
    assert settle(WITH_TANK, HOUSE, [BED, PAD], sizes=[])[0] == WITH_TANK
    assert settle(WITH_TANK, HOUSE, [BED, PAD], sizes=SIZES[:1])[0]["perimeter_m"] == 34.0
