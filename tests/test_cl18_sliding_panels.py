"""CL18: robe sliders and stackers read from panels that pass one another; without a printed name they are not claimed."""
from pb_residential_sliding_panels import sliding_panel_runs
from pb_residential_wall_gap_openings import detect_drawn_plan_openings
from pb_unified_building_takeoff import build_discrepancy_review_checklist

MM = 35.0


def panel(x0, x1, y0, y1):
    return [(0, y0, x0, x1), (0, y1, x0, x1), (1, x0, y0, y1), (1, x1, y0, y1)]


def jamb(x, y0=100.0, y1=102.6):
    return [(1, x, y0, y1)]


TWO = [*panel(100, 121, 100.4, 101.3), *panel(119.5, 140.5, 101.3, 102.2), *jamb(100), *jamb(142)]
THREE = [*panel(100, 121, 100, 101), *panel(119.5, 140.5, 101, 102), *panel(139, 160, 102, 103), *jamb(100, 99.5, 103.5), *jamb(160, 99.5, 103.5)]


def word(text, x, y):
    return (x - 5, y - 2, x + 5, y + 2, text)


def names(segs, *words):
    r = sliding_panel_runs(segs, mm_per_pt=MM, words=words)
    return [(o["opening_category"], o["gap_width_mm"], o["panel_count"]) for o in r["named"]], len(r["unnamed"])


def test_panels_in_front_of_a_robe_are_its_doors_measured_jamb_to_jamb():
    assert names(TWO, word("ROBE", 120, 92)) == ([("robe_slider", 1470.0, 2)], 0)
    assert names(TWO, word("B.I.R.", 120, 92)) == ([("robe_slider", 1470.0, 2)], 0)


def test_the_printed_word_or_door_tag_names_the_rest():
    assert names(THREE, word("STACKER", 130, 140)) == ([("stacker", 2100.0, 3)], 0)
    assert names(THREE, word("D-04", 130, 112)) == ([("stacker", 2100.0, 3)], 0)
    assert names(TWO, word("SLD", 120, 110)) == ([("sliding_door", 1470.0, 2)], 0)


def test_panels_with_nothing_printed_are_set_apart():
    assert names(TWO) == ([], 1)
    assert names(TWO, word("ROBE", 170, 92)) == ([], 1)          # the robe next door


def test_a_window_tag_leaves_them_to_the_window_readers():
    assert names(TWO, word("W07", 120, 110)) == ([], 0)


def test_a_door_and_a_window_named_side_by_side_are_not_one_slider():
    assert names(TWO, word("D03", 108, 110), word("W06", 130, 110)) == ([], 0)
    assert names(TWO, word("D03", 108, 110), word("W06", 130, 118)) == ([("sliding_door", 1470.0, 2)], 0)      # the window's name belongs to the next wall


def test_a_size_as_wide_as_the_panels_names_them_a_door_only_when_as_high_as_one():
    assert names(THREE, word("A24-213", 130, 110)) == ([("stacker", 2100.0, 3)], 0)
    assert names(TWO, word("SD21-148", 120, 110)) == ([("sliding_door", 1470.0, 2)], 0)
    assert names(TWO, word("A12-148", 120, 110)) == ([("window", 1470.0, 2)], 0)
    assert names(THREE, word("A24-361", 130, 110)) == ([], 1)                 # another opening's size


def test_one_panel_or_panels_that_do_not_pass_or_reach_the_jambs_are_nothing():
    robe = word("ROBE", 120, 92)
    assert names([*panel(100, 121, 100.4, 101.3), *jamb(100), *jamb(121)], robe) == ([], 0)
    assert names([*panel(100, 119, 100.4, 101.3), *panel(121, 140, 101.3, 102.2), *jamb(100), *jamb(140)], robe) == ([], 0)
    assert names(TWO[:-1], robe) == ([], 0)                       # no jamb at one end
    assert names([*panel(100, 121, 100.4, 101.3), *panel(119.5, 130, 101.3, 102.2), *jamb(100), *jamb(130)], robe) == ([], 0)


def drawn(segs):
    return [{"type": "s", "color": (0, 0, 0), "width": 0.25, "items": [
        ("l", (lo, level), (hi, level)) if ax == 0 else ("l", (level, lo), (level, hi))]} for ax, level, lo, hi in segs]


def test_detector_adds_the_robe_once_and_lists_the_unnamed():
    r = detect_drawn_plan_openings(drawn(TWO), mm_per_pt=MM, words=[(*word("ROBE", 120, 92),)])
    assert r["counts_by_category"] == {"robe_slider": 1}
    r = detect_drawn_plan_openings(drawn(TWO), mm_per_pt=MM)
    assert r["openings"] == [] and len(r["sliding_panels_without_a_name"]) == 1
    items = build_discrepancy_review_checklist({"drawn_opening_audit": r})["items"]
    assert any(i["category"] == "sliding_panels_without_a_name" and "1470 mm" in i["detail"] for i in items)


def test_framed_panels_that_step_sideways_without_lapping_are_one_stacker():
    from pb_residential_sliding_panels import sliding_panel_runs

    mm = 35.278
    segs = []
    for k in range(3):                                     # glass 1,259 mm, next one 78 mm on and one panel thickness across
        lo, hi, l1 = 299.3 + 37.95 * k, 335.0 + 37.95 * k, 176.0 + 1.14 * k
        segs += [(1, l1, lo, hi), (1, l1 + 1.14, lo, hi), (0, lo, l1, l1 + 1.14), (0, hi, l1, l1 + 1.14)]
    segs += [(0, 298.1, 176.0, 179.42), (0, 412.1, 176.0, 179.42), (0, 297.0, 176.0, 184.5), (0, 413.2, 176.0, 184.5)]
    tag = [(166, 349, 173, 361, "D04")]
    (door,) = sliding_panel_runs(segs, mm_per_pt=mm, words=tag)["named"]
    assert door["opening_category"] == "stacker" and door["panel_count"] == 3 and abs(door["gap_width_mm"] - 4100) < 5
    assert not sliding_panel_runs(segs, mm_per_pt=mm)["named"]


def test_two_sliders_that_meet_at_a_corner_are_read_from_their_printed_sizes():
    from pb_residential_sliding_panels import sliders_of_printed_size
    blue, black = (0.0, 0.0, 1.0), (0.0, 0.0, 0.0)
    path = lambda c, *lines: {"type": "s", "color": c, "width": 0.4, "items": [("l", a, b) for a, b in lines]}
    mm = 1000.0 / 28.35                                                         # 1:100
    across = [path(black, *(((0, y), (85, y)) for y in (0.0, 0.5, 3.0))), path(blue, *(((x, 1.5), (x + 28.5, 1.5)) for x in (0, 28, 56)))]
    down = [path(black, *(((x, 3), (x, 62.5)) for x in (85.0, 85.5, 88.0))), path(blue, ((86.5, 3), (86.5, 33)), ((86.5, 32), (86.5, 62)))]
    word = lambda t, x0, y0, x1, y1: (x0, y0, x1, y1, t)
    words = [word("2430", 30, -12, 42, -6), word("SGD", 44, -12, 56, -6), word("2421", 74, 30, 80, 42), word("SGD", 74, 16, 80, 28)]
    got = sliders_of_printed_size([*across, *down], words, mm_per_pt=mm)
    assert [(s["label"], s["opening_category"], s["panel_count"]) for s in got] == [("2430 SGD", "stacker", 3), ("2421 SGD", "sliding_door", 2)]
    assert [round(s["gap_width_mm"], -2) for s in got] == [3000.0, 2100.0]
    # a frame of another length, or one with no panels in it, is not that door
    assert sliders_of_printed_size(across, [word("2420", 30, -12, 42, -6), words[1]], mm_per_pt=mm) == []
    assert sliders_of_printed_size(across[:1], words[:2], mm_per_pt=mm) == []


def _path(*lines, color=(0.0, 0.0, 0.0)):
    return {"type": "s", "color": color, "width": 0.3, "items": [("l", a, b) for a, b in lines]}


def _word(t, x0, y0, x1, y1):
    return (x0, y0, x1, y1, t)


def test_openings_that_run_up_to_a_cross_wall_are_read_from_their_printed_width():
    from pb_residential_sliding_panels import openings_of_printed_width
    mm = 1000.0 / 28.35
    dashes = [((x, y), (x + 5, y)) for y in (0.0, 1.4) for x in (0.0, 9.1, 18.2)]                     # 23.2 pt = 820 mm
    words = [_word("820", 2, -10, 12, -4), _word("SQ", 14, -10, 20, -4), _word("SET", 22, -10, 32, -4)]
    got = openings_of_printed_width([_path(*dashes)], words, mm_per_pt=mm)
    assert [(g["opening_category"], round(g["gap_width_mm"], -1)) for g in got] == [("open_passage", 820)]
    assert openings_of_printed_width([_path(*dashes)], [_word("1130", 2, -10, 12, -4), *words[1:]], mm_per_pt=mm) == []

    pocket = [((24.7, y), (60, y)) for y in (99.0, 101.6)]
    leaf = [((20.4, y), (45.06, y)) for y in (99.8, 100.8)]
    cross = [((0, 80), (0, 120))]
    words = [_word("870", 2, 90, 12, 96), _word("CSD", 14, 90, 26, 96)]
    got = openings_of_printed_width([_path(*pocket, *leaf, *cross)], words, mm_per_pt=mm)
    assert [(g["opening_category"], g["gap_width_mm"]) for g in got] == [("cavity_slider", 870.0)]
    assert openings_of_printed_width([_path(*pocket, *leaf)], words, mm_per_pt=mm) == []                # nothing for it to close on


def test_a_recess_between_two_facing_windows_is_outdoors_and_its_mouth_is_no_opening():
    from pb_residential_sliding_panels import mouths_of_recesses
    mouth = {"opening_category": "open_passage", "tag_bound": False, "bounds_pdf_pts": [812, 217, 857, 224]}
    left = {"opening_category": "window", "bounds_pdf_pts": [809.6, 224, 812.3, 241]}
    right = {"opening_category": "window", "bounds_pdf_pts": [857.3, 224, 860, 241]}
    assert mouths_of_recesses([mouth, left, right], mm_per_pt=35.28) == [0]
    assert mouths_of_recesses([mouth, left], mm_per_pt=35.28) == []
    assert mouths_of_recesses([dict(mouth, tag_bound=True), left, right], mm_per_pt=35.28) == []
