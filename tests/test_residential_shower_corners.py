"""The end of a bathroom that holds its shower, read with the hall past it, goes back to the bathroom."""
import fitz

from pb_residential_shower_corners import showers_given_back

MM = 35.278                                   # 1:100


def _rooms(wet="ENSUITE", dry="LIVING"):
    ring = lambda a, b, c, d: [[a, b], [c, b], [c, d], [a, d]]
    return [{"region_id": "w", "display_name": wet, "role": "named_region", "area_m2": 3.0, "polygon_pdf_pts": ring(100, 130, 151, 180)},
            {"region_id": "d", "display_name": dry, "role": "named_region", "area_m2": 50.0, "polygon_pdf_pts": [[0, 0], [300, 0], [300, 95], [151, 95], [151, 130], [100, 130], [100, 95], [0, 95]]}]


def _sheet(at=(100, 100, 125, 125), crossed=True):
    page = fitz.open().new_page(width=400, height=300)
    x0, y0, x1, y1 = at
    page.draw_rect(fitz.Rect(*at))
    page.draw_line((x0, y0), (x1, y1))
    if crossed:
        page.draw_line((x0, y1), (x1, y0))
    return page.get_drawings()


def _areas(rows):
    return {r["region_id"]: r["area_m2"] for r in rows}


def test_the_strip_with_the_shower_goes_back_to_the_bathroom():
    out = _areas(showers_given_back(_rooms(), _sheet(), mm_per_pt=MM))
    m2 = (MM / 1000) ** 2
    assert abs(out["w"] - 51 * 80 * m2) < 0.15 and abs(out["d"] - 300 * 95 * m2 - 51 * 5 * m2) < 0.15


def test_nothing_moves_without_a_crossed_box_at_the_edge_of_a_wet_room():
    for rooms, sheet in ((_rooms(), _sheet(crossed=False)), (_rooms(wet="STUDY"), _sheet()), (_rooms(dry="DECK"), _sheet()), (_rooms(), _sheet((100, 60, 125, 85)))):
        assert _areas(showers_given_back(rooms, sheet, mm_per_pt=MM)) == {"w": 3.0, "d": 50.0}
