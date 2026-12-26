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
