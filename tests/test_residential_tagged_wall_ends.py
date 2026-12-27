"""A tagged opening stands between the two wall ends beside its tag, whatever is drawn in it."""
from pb_residential_tagged_wall_ends import openings_between_wall_ends

MM = 35.28
HEAVY, THIN = 0.96, 0.24


def m(v):
    return v / MM


def wall(x0, x1, y=0.0, thick=240.0, w=HEAVY):
    """A level wall: two faces and a line closing each end."""
    return [(w, 0, m(y), m(x0), m(x1)), (w, 0, m(y + thick), m(x0), m(x1)), (w, 1, m(x0), m(y), m(y + thick)), (w, 1, m(x1), m(y), m(y + thick))]


def read(segs, *tags, **k):
    return {o["label"]: o for o in openings_between_wall_ends(segs, [(t, m(x), m(y)) for t, x, y in tags], mm_per_pt=MM, weight=0.68, **k)}


def test_the_tag_finds_the_gap_beside_it():
    glass = [(THIN, 0, m(120), m(3000), m(5100))]
    assert read(wall(0, 3000) + wall(5100, 9000), ("W02", 4000, 900)) == {}, "with no glass drawn it is no window"
    got = read(wall(0, 3000) + wall(5100, 9000) + glass, ("W02", 4000, 900))
    assert abs(got["W02"]["gap_width_mm"] - 2100) < 1 and got["W02"]["opening_category"] == "window"


def test_a_roller_door_is_a_garage_door():
    assert read(wall(0, 1000) + wall(7000, 8000), ("RD01", 4000, 600))["RD01"]["opening_category"] == "garage_door"


def test_a_dimension_strip_has_no_wall_ends():
    assert read(wall(0, 3000, w=THIN) + wall(5100, 9000, w=THIN), ("W02", 4000, 900)) == {}


def test_wall_running_on_is_no_gap():
    assert read(wall(0, 3000) + wall(5100, 9000) + [(HEAVY, 0, m(0), m(0), m(9000))], ("W02", 4000, 900)) == {}


def test_an_opening_already_read_is_not_read_again():
    assert read(wall(0, 3000) + wall(5100, 9000) + [(THIN, 0, m(120), m(3000), m(5100))], ("W02", 4000, 900), taken=[(m(3000), 0, m(5100), m(240))]) == {}


def test_two_windows_meet_at_a_corner_without_a_post():
    level = wall(0, 3000, thick=90.0) + [(THIN, 0, m(0), m(3000), m(4290)), (THIN, 0, m(90), m(3000), m(4290))]
    up = [(HEAVY, 1, m(4200), m(-6000), m(-3000)), (HEAVY, 1, m(4290), m(-6000), m(-3000)), (HEAVY, 0, m(-3000), m(4200), m(4290)),
          (THIN, 1, m(4200), m(-3000), m(90)), (THIN, 1, m(4290), m(-3000), m(90))]
    got = read(level + up, ("W06", 3600, 700), ("W07", 5000, -1500))
    assert abs(got["W06"]["gap_width_mm"] - 1290) < 1 and abs(got["W07"]["gap_width_mm"] - 3090) < 1


def test_a_door_wider_than_a_pair_of_leaves_has_its_glass_drawn():
    gap = wall(0, 3000) + wall(5900, 9000)
    assert read(gap, ("D05", 4400, 900)) == {}
    assert "D05" in read(gap + [(THIN, 0, m(120), m(3000), m(5900))], ("D05", 4400, 900))
    assert "D05" in read(wall(0, 3000) + wall(3900, 9000), ("D05", 3400, 900))
