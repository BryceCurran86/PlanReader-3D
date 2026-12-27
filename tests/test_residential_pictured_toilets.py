"""On a plan that is a picture the pan is seen by its shape: one end round, the other square."""
import cv2
import fitz
import numpy as np
from shapely.geometry import box

from pb_residential_drawn_toilets import drawn_toilets
from pb_residential_pictured_toilets import pictured_pans

MM = 20.0                                                                     # 5 pixels to a point is 4 mm to a pixel


def _page(draw):
    seen = np.full((1000, 1000), 255, np.uint8)
    draw(seen)
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_image(page.rect, stream=cv2.imencode(".png", seen)[1].tobytes())
    page._keep = doc
    return page


def _pan(seen, x=500, y=400):
    cv2.line(seen, (x - 48, y), (x + 48, y), 0, 3)
    cv2.line(seen, (x - 48, y), (x - 48, y + 70), 0, 3)
    cv2.line(seen, (x + 48, y), (x + 48, y + 70), 0, 3)
    cv2.ellipse(seen, (x, y + 70), (48, 44), 0, 0, 180, 0, 3)


def test_a_pan_is_found_and_a_basin_a_bath_and_a_floor_waste_are_not():
    (at,) = pictured_pans(_page(_pan), box(0, 0, 200, 200), mm_per_pt=MM)
    assert abs(at[0] - 100) < 2 and abs(at[1] - 91) < 4
    for other in (lambda s: cv2.rectangle(s, (450, 400), (550, 510), 0, 3), lambda s: cv2.circle(s, (500, 450), 50, 0, 3),
                  lambda s: cv2.ellipse(s, (500, 450), (48, 60), 0, 0, 360, 0, 3)):
        assert pictured_pans(_page(other), box(0, 0, 200, 200), mm_per_pt=MM) == []


def test_a_line_run_into_the_pan_does_not_hide_it():
    def drawn(seen):
        _pan(seen)
        cv2.line(seen, (452, 440), (480, 440), 0, 3)
    assert len(pictured_pans(_page(drawn), box(0, 0, 200, 200), mm_per_pt=MM)) == 1


def test_the_count_is_settled_when_the_toilet_room_shows_its_pan_and_a_bathroom_shows_none():
    room = lambda n, x0, x1: {"display_name": n, "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 200], [x0, 200]]}
    got = drawn_toilets([], [room("WC", 60, 140), room("BATH", 141, 200)], mm_per_pt=MM, page=_page(_pan))
    assert (got["count"], got["settled"], got["doubtful_rooms"]) == (1, True, [])
    assert not drawn_toilets([], [room("WC", 60, 140), room("BATH", 141, 200)], mm_per_pt=MM)["settled"]
