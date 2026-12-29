"""The eaves width comes from the broken roof line round the floor plan, only when it stands the same way off most of the house."""
import fitz
from shapely.geometry import Polygon

from pb_residential_eaves_on_the_floor_plan import eave_width_drawn

MM = 35.2778
HOUSE = Polygon([(100, 100), (400, 100), (400, 200), (350, 200), (350, 300), (100, 300)])


def page_with(outline, dashes="[6 3] 0"):
    page = fitz.open().new_page(width=600, height=500)
    pts = list(outline.exterior.coords)
    for a, b in zip(pts, pts[1:]):
        page.draw_line(a, b, dashes=dashes, width=0.4)
    return page


def test_a_broken_line_all_round_is_the_eaves():
    assert eave_width_drawn(page_with(HOUSE.buffer(450 / MM, join_style=2)), HOUSE, mm_per_pt=MM) == 450


def test_a_solid_line_or_one_side_only_is_not():
    assert eave_width_drawn(page_with(HOUSE.buffer(450 / MM, join_style=2), dashes=None), HOUSE, mm_per_pt=MM) is None
    assert eave_width_drawn(page_with(Polygon([(100, 60), (400, 60), (400, 87), (100, 87)])), HOUSE, mm_per_pt=MM) is None
    assert eave_width_drawn(page_with(HOUSE.buffer(3000 / MM, join_style=2)), HOUSE, mm_per_pt=MM) is None          # a setback line


def test_a_turned_sheet_reads_the_same():
    page = page_with(HOUSE.buffer(600 / MM, join_style=2))
    page.set_rotation(90)
    assert eave_width_drawn(page, HOUSE, mm_per_pt=MM) == 600
