"""A door slot drawn inside a wall, a window cut through the layers of a wall, and one swing on a lightly drawn floor."""
from pb_residential_wall_gap_openings import detect_drawn_plan_openings, detect_wall_gap_openings, tagged_windows_in_drawn_walls

MM = 10.0


def line(a, b, width=0.38):
    return {"type": "s", "color": (0, 0, 0), "fill": None, "width": width, "layer": "", "items": [("l", a, b)],
            "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def pocket_wall(length=72.0):
    faces = [line((0, y), (100, y)) for y in (0, 9)] + [line((172, y), (300, y)) for y in (0, 9)]
    slot = [line((100 - length, y), (100, y)) for y in (1.5, 7.5)] + [line((100 - length, 1.5), (100 - length, 7.5))]
    return faces + slot + [line((172, 0), (172, 9)), line((0, 0), (0, 9))]


def gaps(drawings):
    return [(o["gap_kind"], round(o["gap_width_mm"])) for o in detect_wall_gap_openings(drawings, mm_per_pt=MM, heavy_wall_stroke_pt=0.37)["openings"]]


def test_a_slot_as_long_as_the_gap_beside_it_is_a_sliding_door():
    assert gaps(pocket_wall()) == [("cavity_slider", 720)]
    assert gaps(pocket_wall(length=95.0)) == [], "a slot of another length is not this door's"


def layered(x0=100, x1=161):
    """The outer face runs past; three layers behind it stop at the window."""
    out = [line((0, 0), (400, 0)), line((0, 28), (400, 28))]
    out += [line(span, end) for y in (9, 18, 21) for span, end in (((0, y), (x0, y)), ((x1, y), (400, y)))]
    return out + [line((x0, 0), (x0, 28)), line((x1, 0), (x1, 28)), line((x0 + 4, 3), (x1 - 4, 3), 0.2)]


def test_a_tagged_window_through_the_layers_of_a_wall():
    tag = (125, -30, 136, -22, "W13")
    got = tagged_windows_in_drawn_walls(layered(), mm_per_pt=MM, words=[tag])
    assert [(o["label"], round(o["gap_width_mm"])) for o in got] == [("W13", 610)]
    assert tagged_windows_in_drawn_walls(layered(), mm_per_pt=MM, words=[]) == [], "no tag, no window"
    pier = layered() + [line((130, 0), (130, 28))]
    assert tagged_windows_in_drawn_walls(pier, mm_per_pt=MM, words=[tag]) == [], "a line across the wall between is a pier or another window"


def test_one_swing_and_a_window_prove_a_lighter_wall():
    faces = [line((0, y), (300, y)) for y in (200, 209)]
    wall = [line(a, b) for y in (0, 9) for a, b in (((0, y), (100, y)), ((182, y), (300, y)))] + [line((100, 0), (100, 9)), line((182, 0), (182, 9))]
    window = [line(a, b) for y in (100, 124) for a, b in (((0, y), (60, y)), ((240, y), (300, y)))] + [line((60, 100), (60, 124)), line((240, 100), (240, 124))]
    glass = [line((60, 112), (240, 112), 0.2)]
    k = 82 * 0.5523
    arc = {"type": "s", "color": (0, 0, 0), "fill": None, "width": 0.29, "layer": "", "rect": (100, 9, 182, 91),
           "items": [("c", (182, 9), (182, 9 + k), (100 + k, 91), (100, 91))]}
    leaf = [line((100, 9), (100, 91), 0.29)]
    read = detect_drawn_plan_openings(faces + wall + window + glass + leaf + [arc], mm_per_pt=MM)
    assert {o["opening_category"] for o in read["openings"]} >= {"window"}, read["wall_line_reading"]
    assert read["wall_line_reading"]["stroke_pt"] < 0.7
    without = detect_drawn_plan_openings(faces + wall + leaf + [arc], mm_per_pt=MM)
    assert without["wall_line_reading"]["stroke_pt"] == 0.7, "a lone swing with no window beside it proves nothing"
