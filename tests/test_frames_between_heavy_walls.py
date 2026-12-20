"""Glass between walls that do not end square to each other: two thin frame lines running from heavy wall line to heavy wall line."""
import fitz

from pb_residential_wall_gap_openings import frames_between_heavy_walls

MM = 25.4 / 72 * 100
PT = 1 / MM


def found(frame=(0, 110), thin=0.24, heavy_along=False, jambs=True, length=2800):
    page = fitz.open().new_page(width=600, height=400)
    def line(x0, y0, x1, y1, w):
        page.draw_line((100 + x0 * PT, 200 + y0 * PT), (100 + x1 * PT, 200 + y1 * PT), width=w)
    for x in ((0, length) if jambs else (0,)):
        line(x, -600, x, 110, 0.84)                     # the side of a fin standing out past the frame
    line(-1500, 110, 0, 110, 0.84)                      # the wall face in line with the frame
    for y in frame:
        line(40, y, length - 40, y, thin)
    if heavy_along:
        line(0, 110, length, 110, 0.84)
    return frames_between_heavy_walls(page.get_drawings(), mm_per_pt=MM, wall_stroke_pt=0.7)


def test_glass_between_two_fins_is_an_opening():
    (glass,) = found()
    assert abs(glass["gap_width_mm"] - 2800) < 5 and abs(glass["wall_thickness_mm"] - 110) < 5 and glass["gap_kind"] == "glazed"


def test_walls_shelves_and_treads_are_not():
    assert found(heavy_along=True) == []          # a wall face runs through
    assert found(jambs=False) == []               # nothing stands at one end
    assert found(frame=(0, 250)) == []            # as far apart as treads
    assert found(frame=(0,)) == []
    assert found(thin=0.7) == []
