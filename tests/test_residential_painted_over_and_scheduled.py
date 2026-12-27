"""Openings hidden under a white patch, tagged doors as wide as the schedule says, robe door pairs and stackers named by size."""
import fitz

from pb_residential_drawn_over import as_seen, frames_with_glass
from pb_residential_sliding_panels import name_sliders_by_their_size, pair_of_leaves_printed
from pb_residential_tagged_wall_ends import openings_between_wall_ends
from pb_residential_wall_gap_openings import _share_only_a_corner

MM = 10.0


def stroke(*lines, width=0.7):
    items = [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in lines]
    xs, ys = [p[0] for q in lines for p in q], [p[1] for q in lines for p in q]
    return {"type": "s", "color": (0, 0, 0), "fill": None, "width": width, "items": items, "rect": (min(xs), min(ys), max(xs), max(ys))}


def patch(x0, y0, x1, y1, fill=(1, 1, 1)):
    r = fitz.Rect(x0, y0, x1, y1)
    return {"type": "f", "color": None, "fill": fill, "fill_opacity": 1.0, "width": None, "items": [("re", r, 1)], "rect": tuple(r)}


def level_lines(drawings):
    return sorted((round(i[1].x), round(i[2].x)) for d in drawings if d["color"] for i in d["items"])


def test_a_wall_line_under_a_white_patch_beside_a_tag_is_not_seen():
    wall = stroke(((0, 5), (500, 5)))
    seen = as_seen([wall, patch(100, 0, 280, 10)], [(190, -40)], mm_per_pt=MM)
    assert level_lines(seen) == [(0, 100), (280, 500)]
    assert as_seen([patch(100, 0, 280, 10), wall], [(190, -40)], mm_per_pt=MM) is None, "drawn after the patch, it shows"
    assert as_seen([wall, patch(100, 0, 280, 10)], [(400, -40)], mm_per_pt=MM) is None, "no tag stands at that patch"
    assert as_seen([wall, patch(100, 0, 280, 10, fill=(0.5, 0.5, 0.5))], [(190, -40)], mm_per_pt=MM) is None


def test_a_white_frame_needs_glass_from_end_to_end():
    frame, tags = patch(100, 0, 280, 10), {"W2": (190, -40)}
    assert [o["label"] for o in frames_with_glass([frame, stroke(((100, 5), (280, 5)), width=0.2)], tags, mm_per_pt=MM)] == ["W2"]
    assert frames_with_glass([frame, stroke(((100, 5), (190, 5)), width=0.2)], tags, mm_per_pt=MM) == []


def test_two_windows_at_a_corner_may_share_its_square():
    assert _share_only_a_corner((0, 0, 60, 3), (0, 0, 3, 80))
    assert not _share_only_a_corner((0, 0, 60, 3), (30, -40, 33, 40)), "crossing in the middle is no corner"


def wall_with_gap(width):
    out = []
    for y in (0.0, 9.0):
        out += [(0.7, 0, y, 0.0, 100.0), (0.7, 0, y, 100.0 + width, 500.0)]
    return out


def test_a_tagged_door_takes_only_the_gap_its_schedule_gives():
    tag = [("D4", 160.0, -30.0)]
    read = lambda segs, wide: [o["label"] for o in openings_between_wall_ends(segs, tag, mm_per_pt=MM, weight=0.5, widths={"D4": wide})]
    assert read(wall_with_gap(135), 1320.0) == ["D4"]
    assert read(wall_with_gap(135), 820.0) == []
    floor_edge = (0.7, 0, 9.0, 0.0, 500.0)
    assert read([*wall_with_gap(135), floor_edge], 1320.0) == ["D4"], "one line across is the edge of a floor"
    assert read([*wall_with_gap(135), floor_edge, (0.7, 0, 0.0, 0.0, 500.0)], 1320.0) == [], "a line on both faces is wall"


def test_a_pair_of_robe_doors_is_named_by_the_size_printed_at_it():
    words = [(40, 6, 43, 12, "2"), (44, 6, 47, 12, "x"), (48, 6, 58, 12, "720")]
    assert pair_of_leaves_printed((0, 0, 148, 9), words, mm_per_pt=MM) == 1440.0
    assert pair_of_leaves_printed((0, 0, 148, 9), words[2:], mm_per_pt=MM) is None
    assert pair_of_leaves_printed((0, 0, 90, 9), words, mm_per_pt=MM) is None


def test_a_stacker_is_named_by_its_size_code():
    gap = {"opening_category": "window", "label": None, "bounds_pdf_pts": [0, 0, 215, 9]}
    name_sliders_by_their_size([gap], [(90, 20, 110, 26, "2421"), (112, 20, 124, 26, "STK")], mm_per_pt=MM)
    assert (gap["opening_category"], gap["label"], gap["height_mm"]) == ("stacker", "2421 STK", 2400.0)
    other = {"opening_category": "window", "label": None, "bounds_pdf_pts": [0, 0, 120, 9]}
    name_sliders_by_their_size([other], [(50, 20, 70, 26, "2421"), (72, 20, 84, 26, "STK")], mm_per_pt=MM)
    assert other["opening_category"] == "window"


def test_an_opening_with_its_own_tag_takes_the_scheduled_height_with_its_frame_round_it():
    from pb_residential_opening_heights import heights_from_schedule

    schedule = {"W7A": {"width_mm": 1800.0, "height_mm": 600.0, "frame_pdf_pts": [0, 0, 1, 1]}}
    op = lambda label, wide: {"opening_id": "a", "label": label, "opening_category": "window", "geometric_width_mm": wide, "bounds_pdf_pts": [0, 0, 50, 2]}
    get = lambda o: heights_from_schedule([o], schedule, page_index=0, schedule_page_index=1)
    assert get(op("W7A", 1919.0))[(0, "a")]["height_mm"] == 600.0
    assert not get(op("W7A", 2300.0)) and not get(op("W7A", 1700.0)) and not get(op(None, 1919.0))
