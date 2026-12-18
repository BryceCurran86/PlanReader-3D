"""CL04: a sheet filed sideways or upside down is read upright, and its points still map to the original page."""
import fitz
import pytest

import pb_sheet_orientation as so

NOTES = ["GROUND FLOOR PLAN SCALE", "ALL DIMENSIONS IN MILLIMETRES UNLESS NOTED", "BEDROOM LIVING KITCHEN LAUNDRY GARAGE",
         "CONTRACTOR SHALL VERIFY DIMENSIONS ON SITE", "DRAWING SHEET PROJECT CLIENT REVISION", "NORTH ELEVATION AND SECTION",
         "EXTERNAL WALLS BRICK VENEER CONSTRUCTION", "COPYRIGHT REMAINS WITH THE ARCHITECT"]


def drawing(kind="upright", turn=0, text=True):
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    if text:
        for i, line in enumerate(NOTES):
            page.insert_text((40, 40 + 20 * i), line, fontsize=10)
    page.draw_line((50, 300), (250, 300))
    if kind == "flag":
        page.set_rotation(turn)
        return doc.tobytes()
    if kind == "ink":
        out = fitz.open()
        w, h = (400, 600) if turn % 180 else (600, 400)
        out.new_page(width=w, height=h).show_pdf_page(fitz.Rect(0, 0, w, h), doc, 0, rotate=turn)
        return out.tobytes()
    return doc.tobytes()


def turns_of(payload):
    with fitz.open(stream=payload, filetype="pdf") as doc:
        return so.native_turns(doc)


def word(payload, text="GROUND"):
    with fitz.open(stream=payload, filetype="pdf") as doc:
        page = doc[0]
        return next(fitz.Rect(w[:4]) * page.rotation_matrix for w in page.get_text("words") if w[4] == text)


def test_upright_sheet_is_left_alone():
    assert turns_of(drawing()) == {}


@pytest.mark.parametrize("kind", ["flag", "ink"])
@pytest.mark.parametrize("turn", [90, 180, 270])
def test_turned_sheet_is_righted_and_maps_back(kind, turn):
    payload = drawing(kind, turn)
    turns = turns_of(payload)
    assert turns == {0: 360 - turn if kind == "flag" else turn}   # show_pdf_page turns anticlockwise
    upright = so.upright_pdf(payload, turns)
    assert upright == so.upright_pdf(payload, turns)
    assert turns_of(upright) == {}
    # same place as on the sheet as it was drawn
    assert tuple(word(upright)) == pytest.approx(tuple(word(drawing())), abs=0.5)
    record = so.orientation_record(payload, upright, turns)["pages"][0]
    back = word(upright) * fitz.Matrix(*record["upright_to_original_matrix"])
    assert tuple(back.normalize()) == pytest.approx(tuple(word(payload).normalize()), abs=0.5)


def test_sheet_with_too_little_text_or_mixed_directions_is_not_turned():
    assert turns_of(drawing(text=False)) == {}
    doc = fitz.open()
    page = doc.new_page(width=600, height=600)
    for i, line in enumerate(NOTES):
        page.insert_text((40, 40 + 20 * i), line, fontsize=8)
        page.insert_text((320 + 20 * i, 560), line, fontsize=8, rotate=90)
    assert so.native_turn(page) is None


class Reader:
    """Finds the given boxes; a box image reads only when its black mark is at the top left."""

    def __init__(self, boxes):
        self.found = boxes

    def boxes(self, image):
        return self.found

    def words(self, image):
        return "GROUND FLOOR PLAN" if image.shape[1] > image.shape[0] and image[:8, :8].min() == 0 else "xx"


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_drawn_lettering_is_judged_by_box_shape_then_by_the_words_it_reads(turn):
    import numpy as np

    sheet = np.full((400, 600, 3), 255, np.uint8)
    boxes = [(40, 30 + 35 * i, 160, 50 + 35 * i) for i in range(9)]
    for x0, y0, _x1, _y1 in boxes:
        sheet[y0:y0 + 5, x0:x0 + 5] = 0
    k, (h, w) = turn // 90, sheet.shape[:2]
    for _ in range(k):   # file the sheet turned anticlockwise
        boxes = [(y0, w - x1, y1, w - x0) for x0, y0, x1, y1 in boxes]
        h, w = w, h
    assert so.lettering_turn(np.rot90(sheet, k), Reader(boxes)) == turn
    assert so.lettering_turn(np.rot90(sheet, k), Reader(boxes[:3])) is None


def test_boxes_lying_both_ways_decide_nothing():
    import numpy as np

    image = np.zeros((400, 600, 3), np.uint8)
    both = [(0, 20 * i, 90, 20 * i + 15) for i in range(8)] + [(20 * i, 0, 20 * i + 15, 90) for i in range(8)]
    assert so.lettering_turn(image, Reader(both)) is None


@pytest.mark.parametrize("answers, expected", [
    ([90, 90, 90, None], {0: 90, 1: 90, 2: 90, 3: 90}),   # the set agrees
    ([90, 90, None, None], {0: 90, 1: 90}),               # too few to speak for the set
    ([90, 90, 90, 0, None], {0: 90, 1: 90, 2: 90}),       # one upright sheet: no shared turn
])
def test_sparse_sheet_follows_the_set_only_when_it_all_agrees(monkeypatch, answers, expected):
    doc = fitz.open()
    for _ in answers:
        doc.new_page(width=60, height=40)
    given = iter(answers)
    monkeypatch.setattr(so, "MIN_OCR_PATHS", 0)
    monkeypatch.setattr(so, "lettering_turn", lambda image, reader: next(given))
    assert so.outlined_turns(doc, object()) == expected


def tilted(deg, kind="flag", turn=0, text=True):
    """The sheet turned, then tilted ``deg`` clockwise on screen."""
    with fitz.open(stream=drawing(kind, turn, text), filetype="pdf") as doc:
        page = doc[0]
        for i in range(12):
            page.draw_line(fitz.Point(30, 200 + 12 * i) * page.derotation_matrix, fitz.Point(380, 200 + 12 * i) * page.derotation_matrix)
        page.remove_rotation()
        so._straighten(page, -deg)
        return doc.tobytes()


@pytest.mark.parametrize("deg", [-3.0, -0.4, 0.05, 1.7, 3.0])
@pytest.mark.parametrize("text", [True, False])
def test_small_skew_is_measured_from_text_or_ruled_lines(deg, text):
    with fitz.open(stream=tilted(deg, text=text), filetype="pdf") as doc:
        assert so.page_skews(doc) == {0: pytest.approx(deg, abs=0.002)}


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_turned_and_tilted_sheet_is_squared_up_and_maps_back(turn):
    payload = tilted(1.7, turn=turn)
    with fitz.open(stream=payload, filetype="pdf") as doc:
        turns, skews = so.native_turns(doc), so.page_skews(doc)
    upright = so.upright_pdf(payload, turns, skews)
    with fitz.open(stream=upright, filetype="pdf") as doc:
        assert so.native_turns(doc) == {} and so.page_skews(doc) == {}
        line = next(l for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", ()) if "GROUND" in l["spans"][0]["text"])
    with fitz.open(stream=payload, filetype="pdf") as doc:
        before = next(l for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", ()) if "GROUND" in l["spans"][0]["text"])
    record = so.orientation_record(payload, upright, turns, skews)
    back = fitz.Point(line["spans"][0]["origin"]) * fitz.Matrix(*record["pages"][0]["upright_to_original_matrix"])
    assert tuple(back) == pytest.approx(tuple(before["spans"][0]["origin"]), abs=0.05)
    assert so.drawn_upright(payload, {"sheet_orientation": record}) == upright


def test_lines_at_many_angles_are_not_a_skew():
    doc = fitz.open()
    page = doc.new_page(width=600, height=600)
    for i in range(40):
        page.draw_line((50, 300), (550, 100 + 10 * i))
    assert so.page_skews(doc) == {}


@pytest.mark.parametrize("deg", [0.0, -2.2, 1.3])
def test_scan_skew_is_read_from_its_picture(deg):
    with fitz.open(stream=tilted(deg), filetype="pdf") as doc:
        pix = doc[0].get_pixmap(dpi=150)
        out = fitz.open()
        out.new_page(width=600, height=400).insert_image(fitz.Rect(0, 0, 600, 400), pixmap=pix)
    assert so.page_skews(fitz.open(stream=out.tobytes(), filetype="pdf")).get(0, 0.0) == pytest.approx(deg, abs=0.05)


def test_report_names_the_original_and_overlay_document_is_checked(monkeypatch, tmp_path):
    import pb_geometry_fixed_wall_pipeline as pipe

    payload = drawing("flag", 90)
    path = tmp_path / "plan.pdf"
    path.write_bytes(payload)
    seen = []

    def traced(pdf, *, expected_source_sha256=None, progress=None):
        digest = pipe.sha256(open(pdf, "rb").read()).hexdigest()
        seen.append(digest)
        return {"source_sha256": digest, "pages": [{"pipeline_receipt": {"source_sha256": digest}}],
                "page_selection": [{"page_index": 0, "classification": "floor_plan"}]}
    monkeypatch.setattr(pipe, "_run_upright_geometry", traced)
    report = pipe.run_ordered_geometry(path)
    original = pipe.sha256(payload).hexdigest()
    assert seen != [original] and report["source_sha256"] == original
    assert report["pages"][0]["pipeline_receipt"]["source_sha256"] == original
    assert pipe.sha256(so.drawn_upright(payload, report)).hexdigest() == seen[0]
    report["sheet_orientation"]["upright_copy_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        so.drawn_upright(payload, report)
    assert so.drawn_upright(payload, {}) == payload
    with pytest.raises(ValueError):
        pipe.run_ordered_geometry(path, expected_source_sha256="0" * 64)
