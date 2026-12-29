"""Lines that pass one another like sliding panels, told apart by what is drawn or printed beside them."""
import pytest

from pb_residential_sliding_panels import sliding_panel_runs

MM = 10.0


def panels(x=100.0, y=100.0, each=100.0):
    """Two lapping panels 1,950 mm long together, closing on a jamb at each end."""
    out = []
    for lo, k in ((x, y), (x + each - 5, y + 4)):
        hi = lo + each
        out += [(0, k, lo, hi), (0, k + 4, lo, hi), (1, lo, k, k + 4), (1, hi, k, k + 4)]
    end = x + 2 * each - 5
    return out + [(1, x - 1, y - 4, y + 12), (1, end + 1, y - 4, y + 12)]


def word(text, x, y):
    return (x - 5, y - 3, x + 5, y + 3, text)


def kinds(segs, words=()):
    r = sliding_panel_runs(segs, mm_per_pt=MM, words=words)
    return [n["opening_category"] for n in r["named"]], len(r["unnamed"])


def test_panels_with_nothing_beside_them_are_still_asked_about():
    assert kinds(panels()) == ([], 1)


def test_the_handrail_between_two_flights_is_no_door():
    treads = [(1, 105.0 + 25 * i, 0.0, 99.0) for i in range(7)]
    assert kinds(panels() + treads) == ([], 0)
    assert kinds(panels() + treads[:3]) == ([], 1)


@pytest.mark.parametrize("a, b, left", [("B3.43", "B3.42", 0), ("17", "18", 0), ("B3.43", "B2.42", 1), ("B3.43", "B3.40", 1)])
def test_a_line_between_two_parking_bays_is_no_door(a, b, left):
    assert kinds(panels(), [word(a, 190, -21), word(b, 190, 229)]) == ([], left)


def test_panels_a_later_reader_has_placed_are_not_asked_about_again():
    from pb_residential_wall_gap_openings import still_unnamed

    row = {"bounds_pdf_pts": [100, 100, 295, 108]}
    at = lambda *b: {"bounds_pdf_pts": list(b)}
    assert still_unnamed([row], [at(98, 96, 296, 110)], MM) == []
    assert still_unnamed([row], [at(98, 200, 296, 210), at(296, 60, 304, 140)], MM) == [row]      # another wall, and one round the corner


def test_a_window_printed_with_its_size_after_a_slash_is_read_with_its_height():
    from pb_residential_sliding_panels import sliders_of_printed_size

    line = lambda x0, y0, x1, y1: {"color": (0, 0, 0), "items": [("l", (x0, y0), (x1, y1))]}
    frame = [line(100, y, 280, y) for y in (100, 104, 109)]
    words = [(170, 120, 180, 126, "AW"), (182, 120, 200, 126, "20/18")]
    (w,) = sliders_of_printed_size(frame, words, mm_per_pt=MM)
    assert (w["opening_category"], w["height_mm"], w["width_mm"], w["label"]) == ("window", 2000.0, 1800.0, "20/18 AW")
    assert sliders_of_printed_size(frame, words[1:], mm_per_pt=MM) == []                                   # a date, or a scale
    assert sliders_of_printed_size(frame, [words[0], (182, 120, 200, 126, "20/24")], mm_per_pt=MM) == []   # not that wide
    assert sliders_of_printed_size(frame[:2], words, mm_per_pt=MM) == []                                   # no glass drawn


def test_panels_as_wide_as_the_size_after_a_slash_take_its_name_and_height():
    def one(name, size):
        r = sliding_panel_runs(panels(each=93.0), mm_per_pt=MM, words=[word(name, 180, 130), word(size, 195, 130)])
        return [(n["opening_category"], n["height_mm"], n["width_mm"]) for n in r["named"]], len(r["unnamed"])

    assert one("SD", "21/18") == ([("sliding_door", 2100.0, 1800.0)], 0)
    assert one("AW", "20/18") == ([("window", 2000.0, 1800.0)], 0)
    assert one("AW", "20/24") == ([], 1)
