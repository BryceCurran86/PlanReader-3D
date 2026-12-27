"""Sliding doors that shut against a wall or a corner, found by the width the schedule gives their tag."""
from pb_residential_tagged_wall_ends import sliders_of_scheduled_width

MM = 35.0          # one point
H, T = 0.5, 0.25


def pt(mm):
    return mm / MM


def passage(leaf=True):
    """A passage 1,500 wide between two level walls; an upright wall above it holds a panel, half out."""
    y0, y1 = 100.0, 100.0 + pt(1500)
    segs = [(H, 0, y0, 50.0, 199.0), (H, 0, y0, 201.0, 400.0), (H, 0, y1, 50.0, 400.0), (H, 1, 198.0, 20.0, y0), (H, 1, 202.0, 20.0, y0)]
    if leaf:
        a, b = y0 - pt(750), y0 + pt(750)
        segs += [(T, 1, 199.5, a, b), (T, 1, 200.6, a, b), (T, 0, b, 199.5, 200.6)]
    return segs, ("D7", 195.0, 122.0)


def read(segs, *tags, widths, taken=()):
    return [(o["label"], o["opening_category"], round(o["gap_width_mm"], -1)) for o in
            sliders_of_scheduled_width(segs, tags, mm_per_pt=MM, weight=0.35, widths=widths, taken=taken)]


def test_a_panel_half_out_of_the_wall_shuts_against_the_wall_across():
    segs, tag = passage()
    assert read(segs, tag, widths={"D7": 1500.0}) == [("D7", "cavity_slider", 1500)]


def test_the_schedule_has_to_give_that_width():
    segs, tag = passage()
    assert read(segs, tag, widths={"D7": 1900.0}) == [] and read(segs, tag, widths={}) == []


def test_a_gap_with_no_panel_drawn_is_no_slider():
    segs, tag = passage(leaf=False)
    assert read(segs, tag, widths={"D7": 1500.0}) == []


def test_robe_doors_run_from_wall_to_wall():
    w = pt(1710)
    segs = [(H, 1, 100.0, 50.0, 150.0), (H, 1, 100.0 + w, 60.0, 101.5), (T, 0, 100.0, 100.0, 100.0 + 0.55 * w), (T, 0, 100.8, 100.0 + 0.45 * w, 100.0 + w)]
    assert read(segs, ("D11", 120.0, 108.0), widths={"D11": 1710.0}) == [("D11", "sliding_door", 1710)]


def test_a_door_already_read_is_not_read_again():
    segs, tag = passage()
    assert read(segs, tag, widths={"D7": 1500.0}, taken=[(198.0, 100.0, 202.0, 142.0)]) == []
