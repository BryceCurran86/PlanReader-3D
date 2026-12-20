"""CL16: windows, sliding doors and swing doors that run right up to a wall standing across their own."""
from test_cl16_doorways_with_a_line_across import swing
from test_cl16_tagged_windows_in_drawn_walls import MM, line

from pb_residential_wall_gap_openings import detect_drawn_plan_openings

W = 0.9


def read(drawings):
    return detect_drawn_plan_openings(drawings, mm_per_pt=MM)


def corner_window(glass=(112,), sills=(100, 124), to=200.0):
    """A wall from x=0 to 100, then a window up to the face of a wall standing across at x=200 to 224."""
    plan = [line((0, 100), (100, 100), W), line((0, 124), (100, 124), W), line((100, 100), (100, 124), W),
            line((200, 60), (200, 500), W), line((224, 60), (224, 500), W)]
    return plan + [line((100, y), (to, y), 0.2) for y in (*sills, *glass)]


def test_window_between_a_wall_end_and_a_crossing_wall():
    r = read(corner_window())
    assert [(o["opening_category"], o["bounds_pdf_pts"], o["gap_width_mm"]) for o in r["openings"]] == [("window", [100, 100, 200, 124], 1000.0)]


def test_it_needs_both_sills_and_glass_inside_the_wall():
    assert read(corner_window(glass=()))["openings"] == []
    assert read(corner_window(sills=(100,)))["openings"] == []
    assert read(corner_window(glass=(102,)))["openings"] == []          # a screen lying on the wall's face
    assert read(corner_window(to=260.0))["openings"] == []              # lines that run on past the crossing wall


def test_window_where_one_face_line_runs_on_past_the_junction():
    """The outside face restarts at the crossing wall, the inside face only past it."""
    plan = [line((0, 100), (100, 100), W), line((0, 124), (100, 124), W), line((100, 100), (100, 124), W),
            line((200, 100), (200, 500), W), line((224, 124), (224, 500), W),
            line((200, 100), (500, 100), W), line((224, 124), (500, 124), W)]
    r = read(plan + [line((100, y), (200, y), 0.2) for y in (100, 112, 124)])
    assert [(o["opening_category"], o["bounds_pdf_pts"]) for o in r["openings"]] == [("window", [100, 100, 200, 124])]


def hung_on_cross_wall(weight=W):
    """Cross wall at x=176 to 200, door 200 to 282 below y=109, then the wall (or a bench edge) carrying on."""
    return [line((176, -200), (176, 100), W), line((200, -200), (200, 109), W), line((0, 109), (200, 109), W), line((0, 100), (176, 100), W),
            line((282, 100), (700, 100), weight), line((282, 109), (700, 109), weight), line((282, 100), (282, 109), weight),
            line((200, 109), (282, 109), 0.2), line((200, 100), (282, 100), 0.2)]


def test_door_hung_on_a_crossing_wall_is_read():
    r = read(hung_on_cross_wall() + swing(200, 109))
    assert [(o["opening_category"], round(o["bounds_pdf_pts"][0]), round(o["bounds_pdf_pts"][2])) for o in r["openings"]] == [("door", 200, 282)]


def test_cupboard_door_beside_a_bench_edge_is_not_a_door_in_a_wall():
    r = read(hung_on_cross_wall(weight=0.24) + swing(200, 109))
    assert r["openings"] == [] and len(r["abstained_arcs"]) == 1
