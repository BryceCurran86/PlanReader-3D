"""North American sheets break the dimension line for its number, and a small house has only a handful of sizes."""
import pb_residential_scale_chains as chains
from pb_imperial_sheets import set_drawn_in_feet

PT = 25.4 / 72.0


def _house(ratio, *, numbers_across=False, shrink=1.0):
    """A plan with three sizes along and three up the sheet, each on its own broken line between two ticks."""
    tokens, items = [], []
    for n, (wide, high) in enumerate(((10973, 4877), (8382, 5182), (9982, 5893))):
        for axis, mm in (("h", wide), ("v", high)):
            a, level = 100.0, 40.0 + 20.0 * n
            b = a + mm / (PT * ratio)
            mid = (a + b) / 2
            flip = (lambda u, v: (u, v)) if axis == "h" else (lambda u, v: (v, u))
            line = lambda u0, v0, u1, v1: items.append(("l", flip(u0, v0), flip(u1, v1)))
            line(a, level, mid - 11, level), line(mid + 11, level, b, level)
            line(a, level - 3, a, level + 3), line(b, level - 3, b, level + 3)
            across = axis == "v" and numbers_across
            box = (mid - 3, level - 6, mid + 3, level + 6) if across else (mid - 8, level - 3, mid + 8, level + 3)
            tokens.append((str(round(mm * shrink)), box if axis == "h" else (box[1], box[0], box[3], box[2])))
    return tokens, [{"items": items}]


def test_six_sizes_on_broken_lines_prove_a_quarter_inch_to_the_foot():
    for across in (False, True):
        with set_drawn_in_feet():
            found = chains.scale_from_chains(*_house(48, numbers_across=across))
        assert found and found["agreeing_intervals"] == 6
        assert abs(found["mm_per_pt"] / (PT * 48) - 1) < 0.001


def test_six_sizes_are_not_enough_at_any_other_scale():
    assert chains.dimension_intervals(*_house(48)) == []          # a metric set is read as it always was
    with set_drawn_in_feet():
        assert chains.scale_from_chains(*_house(50)) is None
        assert chains.scale_from_chains(*_house(48, shrink=1.03)) is None      # printed at another size: the scale is not a feet one


def test_two_lines_far_apart_are_not_one_broken_line():
    lines = [(40.0, 100.0, 200.0), (40.0, 300.0, 400.0)]
    assert chains._broken_for_its_number(lines, (242.0, 258.0), (37.0, 43.0), 6.0) == []
    assert chains._broken_for_its_number([(40.0, 100.0, 235.0), (40.0, 265.0, 400.0)], (242.0, 258.0), (37.0, 43.0), 6.0) == [(0.0, (40.0, 100.0, 400.0), 250.0)]
