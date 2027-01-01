"""A wall drawn as one closed box still has faces and ends, so the doorway beside it is found."""
import fitz
import pytest

from pb_residential_wall_gap_openings import detect_drawn_plan_openings
from pb_residential_walls_in_boxes import boxed_walls_as_lines, less_the_piers

MM = 50.0
PT = 1.0 / MM
K = 0.5522847


def drawings(width=0.96):
    """Two lengths of 100 mm wall with an 820 door between them, its swing below."""
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    shape = page.new_shape()
    for x0, x1 in ((40.0, 120.0), (120.0 + 820 * PT, 240.0)):
        shape.draw_quad(fitz.Quad((x0, 100), (x1, 100), (x0, 102), (x1, 102)))
        shape.finish(color=(0, 0, 0), width=width, closePath=True)
    r, x, y = 820 * PT, 120.0, 102.0
    shape.draw_bezier((x + r, y), (x + r, y + K * r), (x + K * r, y + r), (x, y + r))
    shape.finish(color=(0, 0, 0), width=0.24, closePath=False)
    shape.draw_line((x, y), (x, y + r))
    shape.finish(color=(0, 0, 0), width=0.24)
    shape.commit()
    page = fitz.open("pdf", doc.tobytes())[0]
    return page.get_drawings()


def doors(ink):
    got = detect_drawn_plan_openings(ink, mm_per_pt=MM, region_of_interest=(0, 0, 300, 200))
    return [o for o in got["openings"] if "swing" in str(o.get("kind"))]


def test_the_page_reader_gives_a_boxed_wall_as_one_shape():
    assert any(i[0] in ("qu", "re") for d in drawings() for i in d["items"])


def test_the_door_between_two_boxed_walls_is_found():
    (door,) = doors(boxed_walls_as_lines(drawings(), MM))
    assert doors(drawings()) == []                              # what the boxes hid
    assert door["bounds_pdf_pts"] == pytest.approx([120.0, 100.0, 120.0 + 820 * PT, 102.0], abs=0.1)
    assert door["measured_opening_width_mm"] == pytest.approx(820, abs=5)


def test_everything_keeps_its_place_and_what_is_no_wall_is_left_alone():
    ink = drawings()
    out = boxed_walls_as_lines(ink, MM)
    assert len(out) == len(ink) and [d["rect"] for d in out] == [d["rect"] for d in ink]
    fine = drawings(width=0.2)
    assert boxed_walls_as_lines(fine, MM) is fine               # a cupboard or a window frame
    assert boxed_walls_as_lines(ink, 400.0) is ink              # as thick as a room at this scale
    assert boxed_walls_as_lines(ink, None) is ink


def box(line_at=None):
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    shape = page.new_shape()
    shape.draw_quad(fitz.Quad((40, 100), (80, 100), (40, 102), (80, 102)))
    shape.finish(color=(0, 0, 0), width=0.96, closePath=True)
    if line_at:
        shape.draw_line((40, line_at), (80, line_at))
        shape.finish(color=(0, 0, 0), width=0.24)
    shape.commit()
    return fitz.open("pdf", doc.tobytes())[0].get_drawings()


def test_a_solid_wall_or_a_window_in_its_frame_stays_a_box():
    assert boxed_walls_as_lines(box(), MM)[0]["items"][0][0] == "l"
    solid = [dict(box()[0], type="fs", fill=(0.0, 0.0, 0.0))]
    assert boxed_walls_as_lines(solid, MM) is solid
    assert boxed_walls_as_lines(box(line_at=101.0), MM)[0]["items"][0][0] == "re"


def test_a_pier_between_two_windows_is_no_window():
    def left(*painted):
        page = fitz.open().new_page(width=300, height=200)
        for box, colour in painted:
            page.draw_rect(fitz.Rect(box), color=None, fill=colour)
        found = {"openings": [{"gap_kind": "glazed", "bounds_pdf_pts": [40, 100, 80, 104]}, {"gap_kind": "open", "bounds_pdf_pts": [40, 100, 80, 104]}]}
        return [o["gap_kind"] for o in less_the_piers(found, page, MM)["openings"]]

    grey, white = (0.5, 0.5, 0.5), (1, 1, 1)
    assert left(((30, 100, 90, 101.8), grey)) == ["open"]
    assert left(((30, 100, 90, 101.8), grey), ((50, 99, 70, 103), white)) == ["glazed", "open"]      # covered where the window stands
    assert left(((30, 100, 90, 100.4), grey)) == ["glazed", "open"]                                  # a frame line, not a wall
    lines = [((30, y, 90, y + 0.25), (0, 0, 0)) for y in (100.0, 100.6, 101.2, 101.8)]
    assert left(*lines) == ["glazed", "open"]                                                         # the close lines of a window frame
    assert left(((30, 100, 90, 104), (0.6, 0.8, 1.0))) == ["glazed", "open"]                          # glass shown in blue
