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


def _tiled_house():
    """A sheet whose walls are a picture in four tiles, with real lettering and a dimension line laid over it."""
    import io

    import fitz
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (3368, 2380), "white")
    ink = ImageDraw.Draw(im)
    for inset in (0, 28):                                              # two bare lines to a wall
        ink.rectangle([600 + inset, 500 + inset, 2600 - inset, 1800 - inset], outline="black", width=4)
    for x in (1600, 1628):
        ink.line([x, 528, x, 1772], fill="black", width=4)
    for k in range(50):                                                # a tiled floor, so there are ruled lines both ways
        ink.line([700 + 16 * k, 560, 700 + 16 * k, 900], fill=(90, 90, 90), width=1)
        ink.line([700, 560 + 6 * k, 1484, 560 + 6 * k], fill=(90, 90, 90), width=1)
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    for x in (0, 1):
        for y in (0, 1):
            part = io.BytesIO()
            im.crop((x * 1684, y * 1190, (x + 1) * 1684, (y + 1) * 1190)).save(part, "PNG")
            page.insert_image(fitz.Rect(x * 421, y * 297.5, (x + 1) * 421, (y + 1) * 297.5), stream=part.getvalue())
    page.draw_line(fitz.Point(150, 90), fitz.Point(650, 90), width=0.3)
    page.insert_text(fitz.Point(60, 560), "GROUND FLOOR PLAN", fontsize=14)
    page.insert_text(fitz.Point(60, 578), "SCALE 1:100", fontsize=8)
    for k in range(30):
        page.insert_text(fitz.Point(200 + (k % 6) * 30, 260 + (k // 6) * 20), "BED", fontsize=7)
    return doc


def test_a_plan_drawn_as_picture_tiles_with_bare_walls_is_redrawn_without_its_dimension_lines(monkeypatch):
    from types import SimpleNamespace

    import fitz
    import pb_source_floor_plan_page_scope as scope
    from pb_residential_scan_redraw import scans_redrawn

    plan = SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN)
    monkeypatch.setattr(scope, "_classify_owned_pdf_scope", lambda payload: SimpleNamespace(decisions=(plan,)))

    data, drawn = scans_redrawn(_tiled_house().tobytes(), lambda: None)
    assert list(drawn) == [0]
    with fitz.open(stream=data, filetype="pdf") as out:
        page = out[0]
        lines = [it for d in page.get_drawings() for it in d["items"] if it[0] == "l"]
        assert not page.get_images() and "BED" in page.get_text()
        assert not [l for l in lines if abs(l[1].y - 90) < 3 and abs(l[2].y - 90) < 3]        # the dimension line is not a wall
        assert [l for l in lines if abs(l[1].y - 125) < 3 and abs(l[2].x - l[1].x) > 400]      # the outside wall is


def test_tiled_pictures_the_painted_wall_reading_can_follow_are_left_alone(monkeypatch):
    from types import SimpleNamespace

    import pb_residential_scan_redraw as S
    import pb_source_floor_plan_page_scope as scope

    plan = SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN)
    monkeypatch.setattr(scope, "_classify_owned_pdf_scope", lambda payload: SimpleNamespace(decisions=(plan,)))
    monkeypatch.setattr(S, "_walls_not_painted", lambda page: False)
    payload = _tiled_house().tobytes()
    assert S.scans_redrawn(payload, lambda: None) == (payload, {})
