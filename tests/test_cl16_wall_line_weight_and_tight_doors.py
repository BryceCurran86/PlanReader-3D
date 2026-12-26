"""CL16: openings are read whatever pen a draughting office draws its walls with, and never invented from wall piers."""
import math

from pb_residential_swing_door_arcs import find_swing_arcs
from pb_residential_wall_gap_openings import detect_drawn_plan_openings, printed_tag_shortfall

MM = 10.0    # 1 pt = 10 mm
BLACK = (0.0, 0.0, 0.0)


def line(a, b, width=0.35, layer=""):
    return {"type": "s", "color": BLACK, "fill": None, "width": width, "layer": layer, "items": [("l", a, b)],
            "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def wall(x0, x1, y, thick=9.0, **kw):
    return [line((x0, y), (x1, y), **kw), line((x0, y + thick), (x1, y + thick), **kw),
            line((x0, y), (x0, y + thick), **kw), line((x1, y), (x1, y + thick), **kw)]


def swing(hinge, r, chords=0, leaf=4.0, width=0.18):
    """A door hung at the left jamb, closing to the right, open downwards; leaf drawn as a thin box."""
    x, y = hinge
    n = chords or 12
    pts = [(x + r * math.cos(t * math.pi / 2 / n), y + r * math.sin(t * math.pi / 2 / n)) for t in range(n + 1)]
    arc = [line(a, b, width) for a, b in zip(pts, pts[1:])] if chords else [
        {**line(pts[0], pts[-1], width), "items": [("l", a, b) for a, b in zip(pts, pts[1:])]}]
    return arc + [line((x, y), (x, y + r), width), line((x + leaf, y), (x + leaf, y + r), width),
                  line((x, y), (x + leaf, y), width), line((x, y + r), (x + leaf, y + r), width)]


def two_doors(**kw):
    out = []
    for y in (100.0, 400.0):
        out += wall(0, 200, y, **kw) + wall(282, 500, y, **kw) + swing((200, y + 9), 82)
    return out


def doors(result):
    return [o for o in result["openings"] if o["opening_category"] == "door"]


def test_light_wall_lines_are_found_because_door_swings_close_on_their_gaps():
    r = detect_drawn_plan_openings(two_doors(width=0.35), mm_per_pt=MM)
    assert len(doors(r)) == 2 and r["abstained_arcs"] == []
    assert r["wall_line_reading"]["stroke_pt"] == 0.35 and r["wall_line_reading"]["swings_closed_at_default"] == 0


def test_usual_wall_weight_is_kept_when_it_already_explains_the_swings():
    r = detect_drawn_plan_openings(two_doors(width=0.9), mm_per_pt=MM)
    assert len(doors(r)) == 2 and r["wall_line_reading"]["stroke_pt"] == 0.7


def test_without_door_swings_a_light_line_is_not_taken_for_a_wall():
    r = detect_drawn_plan_openings(wall(0, 200, 100) + wall(282, 500, 100), mm_per_pt=MM)
    assert r["openings"] == []


def test_arc_drawn_as_touching_chords_longer_than_a_dash_is_one_swing():
    arcs = find_swing_arcs(swing((0, 0), 90, chords=8), MM)     # 177 mm chords
    assert len(arcs) == 1 and abs(arcs[0].radius_pt - 90) < 0.5
    apart = [d for i, d in enumerate(swing((0, 0), 90, chords=8)) if i != 3]
    assert find_swing_arcs(apart, MM) == []


def test_door_hung_against_a_cross_wall_needs_its_swing():
    cross = [line((191, 0), (191, 400), 0.9), line((200, 0), (200, 400), 0.9)]
    tight = cross + wall(282, 500, 100, width=0.9)
    r = detect_drawn_plan_openings(tight + swing((200, 109), 82), mm_per_pt=MM)
    assert [round(o["bounds_pdf_pts"][0]) for o in doors(r)] == [200] and doors(r)[0]["measured_leaf_width_mm"] == 820.0
    assert detect_drawn_plan_openings(tight, mm_per_pt=MM)["openings"] == []


def test_pier_whose_lines_lost_their_layer_name_is_not_a_window():
    layer = "Walls - Exterior"
    plan = two_doors(width=0.5, layer=layer)
    plan += wall(0, 150, 700, 12.0, width=0.5, layer=layer) + wall(260, 400, 700, 12.0, width=0.5, layer=layer)
    pier = [line((150, 704), (260, 704), 0.5), line((150, 706), (260, 706), 0.1)]
    window = [line((150, 704), (260, 704), 0.1), line((150, 706), (260, 706), 0.1)]
    clutter = [line((0, 109), (500, 109), 0.5, "Roof")]        # another trade's line over the doorways forces the layer reading
    glazed = lambda extra: [o for o in detect_drawn_plan_openings(plan + clutter + extra, mm_per_pt=MM)["openings"]
                            if o.get("gap_kind") == "glazed"]
    assert len(glazed(window)) == 1 and glazed(pier) == []


def test_tags_printed_without_an_opening_are_reported():
    words = [(x, 0, x + 5, 5, t) for x, t in ((0, "W01"), (10, "W02"), (20, "W-03"), (30, "W01"), (40, "D1"), (50, "WM"))]
    rows = printed_tag_shortfall(words, [{"gap_kind": "glazed"}, {"kind": "swing"}])
    assert rows == [{"kind": "window", "tags_printed": 3, "openings_read": 1, "tags": ["W01", "W02", "W03"]}]


def test_unrelated_openings_do_not_hide_distinct_tag_shortfalls():
    words = [(x, 0, x + 5, 5, tag) for x, tag in ((0, "W1"), (10, "W2"), (20, "D1"), (30, "D2"))]
    candidates = [
        {"gap_kind": "glazed"},
        {"kind": "swing"},
        {"opening_category": "open_passage"},
        {"opening_category": "sliding_door", "gap_kind": "glazed"},
    ]
    rows = {r["kind"]: r for r in printed_tag_shortfall(words, candidates)}
    assert rows["window"]["openings_read"] == 1
    assert rows["door"]["openings_read"] == 1
