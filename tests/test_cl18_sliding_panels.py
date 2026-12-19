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
