"""Scanned sheets redrawn as lines."""
import numpy as np
import fitz

import pb_residential_scan_redraw as R


def _drawn(tilt=0.0):
    """A sheet with a walled room, a door swing and enough ruled lines to be a drawing, as a picture on a page."""
    import cv2

    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    shape = page.new_shape()
    for r in ((100, 100, 500, 106), (100, 400, 500, 406), (100, 100, 106, 406), (494, 100, 500, 406)):
        shape.draw_rect(fitz.Rect(r))
        shape.finish(fill=(0, 0, 0), color=(0, 0, 0), width=0.5)
    for k in range(60):
        shape.draw_line((540, 60 + 7 * k), (780, 60 + 7 * k))
        shape.draw_line((540 + 4 * k, 60), (540 + 4 * k, 480))
    shape.finish(color=(0, 0, 0), width=0.5, closePath=False)
    shape.commit()
    pix = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY)
    grey = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    if tilt:
        grey = cv2.warpAffine(grey, cv2.getRotationMatrix2D((pix.width / 2, pix.height / 2), tilt, 1), (pix.width, pix.height), borderValue=255)
        grey = cv2.GaussianBlur(grey, (3, 3), 0.7)
    out = fitz.open()
    new = out.new_page(width=842, height=595)
    new.insert_image(new.rect, stream=cv2.imencode(".png", grey)[1].tobytes())
    return doc, out


def test_a_scanned_drawing_becomes_lines_where_they_were():
    _doc, scan = _drawn()
    data, drawn = R.scans_redrawn(scan.tobytes(), lambda: None)
    assert list(drawn) == [0]
    page = fitz.open(stream=data, filetype="pdf")[0]
    faces = {round(i[1].y) for d in page.get_drawings() for i in d["items"] if i[0] == "l" and abs(i[1].y - i[2].y) < 0.1 and abs(i[1].x - i[2].x) > 350}
    assert any(abs(f - 106) <= 1 for f in faces) and any(abs(f - 400) <= 1 for f in faces)


def test_a_sheet_drawn_as_lines_is_left_as_it_is():
    doc, _scan = _drawn()
    data = doc.tobytes()
    assert R.scans_redrawn(data, lambda: None) == (data, {})


def test_a_letter_that_is_a_picture_is_not_a_drawing():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, pixmap=fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 400, 600), False))
    assert R.scans_redrawn(doc.tobytes(), lambda: None)[1] == {}


def test_a_soft_tilted_scan_is_still_seen_to_be_tilted():
    from pb_sheet_orientation import page_skew

    _doc, scan = _drawn(tilt=0.8)
    assert abs(abs(page_skew(scan[0])) - 0.8) <= 0.15


def test_figures_from_a_scan_are_to_be_checked():
    schedule = {"rows": [{"key": "floor", "status": "Measured", "quantity": 100.0, "note": "Inside wall faces"}, {"key": "roof", "status": "Needs review", "quantity": None, "note": ""}]}
    R.as_read_from_a_scan(schedule)
    assert schedule["rows"][0]["status"] == "Needs review" and schedule["rows"][0]["note"].startswith(R.SCAN_NOTE)
    assert schedule["rows_needing_review"] == 2 and not schedule["rows"][1]["note"]


def test_two_glass_lines_close_together_are_two_lines():
    assert [round(p) for p, _t in R._two_strokes(np.array([0.1, 0.8, 0.2, 0.8, 0.1]))] == [2, 4] or len(R._two_strokes(np.array([0.1, 0.8, 0.2, 0.8, 0.1]))) == 2
    assert R._two_strokes(np.array([0.1, 0.8, 0.9, 0.8, 0.1])) == []
