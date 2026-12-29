"""Two glass walls that meet at a thin post are read; one alone, or a post with no tag by it, is not."""
from pb_residential_glass_at_posts import glass_from_wall_to_post

MM = 10.0
POST = [(0.2, 1, 500.0, 100.0, 115.0), (0.2, 1, 515.0, 100.0, 115.0), (0.2, 0, 100.0, 500.0, 515.0), (0.2, 0, 115.0, 500.0, 515.0)]
FIXED = [(0.1, 0, y, 200.0, 500.0) for y in (100.0, 107.0, 115.0)] + [(1.0, 1, 200.0, 90.0, 200.0)]
SLIDER = [(0.1, 1, 500.0, 115.0, 400.0), (0.1, 1, 515.0, 115.0, 400.0), (0.1, 1, 505.0, 115.0, 260.0), (0.1, 1, 510.0, 255.0, 400.0), (1.0, 0, 400.0, 420.0, 515.0)]


def read(segs, tags, taken=()):
    return [(o["label"], o["opening_category"], o["gap_width_mm"]) for o in glass_from_wall_to_post(segs, tags, mm_per_pt=MM, weight=0.7, taken=taken)]


def test_both_sides_of_the_corner_are_read():
    segs = POST + FIXED + SLIDER
    assert read(segs, [("W9", 350.0, 80.0), ("SD7", 540.0, 250.0)]) == [("W9", "window", 3000.0), ("SD7", "sliding_door", 2850.0)]
    assert read(segs, [("W9", 350.0, 80.0)]) == [("W9", "window", 3000.0), (None, "sliding_door", 2850.0)]


def test_anything_less_says_nothing():
    segs = POST + FIXED + SLIDER
    assert read(segs, []) == [] and read(segs, [("W9", 350.0, 400.0)]) == []                 # no tag, or one far from either
    assert read(POST + FIXED, [("W9", 350.0, 80.0)]) == []                                   # one side only
    assert read(FIXED + SLIDER, [("W9", 350.0, 80.0)]) == []                                 # no post
    assert read(segs + [(1.0, 0, 107.0, 200.0, 500.0)], [("W9", 350.0, 80.0)]) == []         # wall, not glass
    assert read(segs, [("W9", 350.0, 80.0)], taken=[(200.0, 100.0, 500.0, 115.0)]) == []     # read already
