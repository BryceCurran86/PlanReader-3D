"""CL02: the plan on a shared sheet is traced on its own, at the scale its printed sizes prove."""
import fitz
import pytest

from pb_residential_ingestion_suite import _SCALE_RATIO_RE, _printed_plan_scale
from pb_residential_scale_chains import scale_from_chains
from pb_sheet_drawing_isolation import find_other_drawings, ink_blocks, isolated_pdf


def sheet(detail_at=(620, 60), bridge=False, rooms=("KITCHEN", "BED 1", "BATH")):
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.draw_rect(fitz.Rect(60, 120, 460, 420), width=2)
    for k, name in enumerate(rooms):
        page.draw_line((60 + 130 * k, 120), (60 + 130 * k, 420), width=2)
        page.insert_text((80 + 130 * k, 250), name, fontsize=9)
    page.insert_text((200, 440), "FLOOR PLAN", fontsize=11)
    page.insert_text((200, 452), "SCALE 1:100", fontsize=8)
    if detail_at:
        x, y = detail_at
        page.insert_text((x, y), "TYPICAL DETAIL", fontsize=9)
        page.insert_text((x, y + 11), "SCALE 1:20", fontsize=8)
        for k in range(4):
            page.draw_rect(fitz.Rect(x + 30 * k, y + 22, x + 20 + 30 * k, y + 90), width=1)
        if bridge:
            page.draw_line((460, 300), (x + 5, y + 80), width=1)
    return doc


def drawn(data, page=0):
    return sorted(tuple(round(v, 1) for v in d["rect"]) for d in fitz.open(stream=data, filetype="pdf")[page].get_drawings())


def test_detail_is_cleared_and_the_plan_left_as_drawn():
    doc, alone = sheet(), sheet(detail_at=None)
    areas = find_other_drawings(doc[0])
    assert [a["view_type"] for a in areas] == ["detail"]
    clean = isolated_pdf(doc.tobytes(), {0: areas})
    assert drawn(clean) == drawn(alone.tobytes())
    text = fitz.open(stream=clean, filetype="pdf")[0].get_text()
    assert "DETAIL" not in text and "1:20" not in text and "1:100" in text and "KITCHEN" in text


def test_drawing_that_touches_the_plan_is_not_cut_away():
    assert find_other_drawings(sheet(bridge=True)[0]) is None


def test_drawing_shown_as_a_picture_is_not_half_cleared():
    doc = sheet()
    pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 40, 40), False)
    pix.clear_with(90)
    doc[0].insert_image(fitz.Rect(700, 100, 830, 260), pixmap=pix)
    assert find_other_drawings(doc[0]) is None


def test_sheet_without_another_named_drawing_has_nothing_to_set_apart():
    assert find_other_drawings(sheet(detail_at=None)[0]) is None


def test_blocks_are_parted_by_blank_paper_only():
    assert len(ink_blocks([(0, 0, 10, 10), (15, 0, 25, 10), (60, 0, 70, 10)], 18.0)) == 2


def test_clock_time_is_not_a_scale():
    assert _SCALE_RATIO_RE.search("28-11-2025 1:50:18") is None
    assert _SCALE_RATIO_RE.search("01:50:18") is None
    assert _SCALE_RATIO_RE.search("SCALE 1 : 75").group(1) == "75"


def test_scale_beside_the_plan_title_wins_over_one_typed_earlier():
    page = fitz.open().new_page(width=842, height=595)
    page.insert_text((700, 60), "WALL SECTION 1:50", fontsize=8)
    page.insert_text((200, 500), "GROUND FLOOR PLAN", fontsize=11)
    page.insert_text((200, 514), "1:100", fontsize=8)
    assert _printed_plan_scale(page, page.get_text()) == 100


def chains(mm_per_pt, sizes=(3000, 4500, 2000, 3600), rows=3):
    tokens, paths = [], []
    for row in range(rows):
        for axis in ("h", "v"):
            level, at = 20.0 + 40 * row, 100.0
            length = sum(sizes) / mm_per_pt

            def line(a, b):
                a, b = (a, b) if axis == "h" else (a[::-1], b[::-1])
                paths.append({"items": [("l", fitz.Point(a), fitz.Point(b))]})

            line((at, level), (at + length, level))
            line((at, level - 4), (at, level + 4))
            for mm in sizes:
                end = at + mm / mm_per_pt
                line((end, level - 4), (end, level + 4))
                c = (at + end) / 2
                box = (c - 8, level - 9, c + 8, level - 2)
                tokens.append((str(mm), box if axis == "h" else (box[1], box[0], box[3], box[2])))
                at = end
    return tokens, paths


def test_sheet_saved_at_another_size_is_measured_by_its_printed_sizes():
    true = 25.4 / 72 * 75 * 2 ** 0.5        # 1:75 on A2, saved at A3
    found = scale_from_chains(*chains(true))
    assert found["mm_per_pt"] == pytest.approx(true, rel=1e-4) and found["agreeing_intervals"] == 24


def test_a_few_or_conflicting_sizes_do_not_set_the_scale():
    assert scale_from_chains(*chains(35.0, rows=1)) is None
    tokens, paths = chains(35.0)
    muddled = [(str(int(t) + 137 * (i + 1)), b) for i, (t, b) in enumerate(tokens)]
    assert scale_from_chains(muddled, paths) is None
