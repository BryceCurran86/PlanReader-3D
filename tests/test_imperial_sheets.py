import fitz
import pytest

from pb_imperial_sheets import drawn_in_feet, feet_and_inches, in_millimetres, length_mm, scale_ratio, sheets_in_millimetres, set_drawn_in_feet, usual_scales


@pytest.mark.parametrize("said,mm", [("12'-6\"", 3810), ("12' - 6 1/2\"", 3822.7), ("12\u2019-6\u00bd\u201d", 3822.7), ("0'-4 1/2\"", 114.3), ("12'", 3657.6),
                                     ("8\"", 203.2), ("5/8\"", 15.875), ("3'-0''", 914.4), ("100'-0\"", 30480), ("2'-6 3/4\"", 781.05), ("10'-81/2\"", 3263.9), ("7'-111/2\"", 2425.7), ("8'-1/4\"", 2444.75)])
def test_a_size_in_feet_and_inches(said, mm):
    assert length_mm(said) == pytest.approx(mm)


@pytest.mark.parametrize("said", ["12\u00b034'50\"", "3810", "12'-14\"", "1:100", "A1", "BED 2", "", "O'BRIEN", "12.5'"])
def test_what_is_not_a_size(said):
    assert length_mm(said) is None


@pytest.mark.parametrize("said,n", [("SCALE: 1/4\" = 1'-0\"", 48), ("1/8\"=1'-0\"", 96), ("3/16\" = 1'-0\"", 64), ("1 1/2\" = 1'-0\"", 8), ("1\" = 20'", 240),
                                    ("\u00bc\u201d = 1\u2019-0\u201d", 48), ("1:100", None),
                                    ("SCALE: 1/4\"   =    1'-0\"", 48), ("SCALE  1\" : 1 ' - 0 \"", 12)])
def test_a_scale_in_feet(said, n):
    assert scale_ratio(said) == n


@pytest.mark.parametrize("said,metric", [("12'-0\" x 14'-6\"", "3658 x 4420"), ("SCALE: 1/4\" = 1'-0\"", "SCALE: 1:48"), ("3068", "914x2032"), ("2040 DH", "610x1219 DH"),
                                         ("16070", "4877x2134"), ("2026", "2026"), ("12'-6\" [3810]", "3810"), ("9'-0\" CLG.", "2743 CLG."), ("KITCHEN", "KITCHEN"),
                                         ("UNIT 3068 OAK ST", "UNIT 3068 OAK ST"), ("667 SF", "61.97 m\u00b2"), ("155.61 ft\u00b2", "14.46 m\u00b2"), ("C.H = 10.92 FT", "C.H = 3328"), ("19.26' CRZ radius", "5870 CRZ radius"),
                                         ("FIRST FLOOR: 1663.26 sqft", "FIRST FLOOR: 154.52 m\u00b2"), ("2,303 SQ. FT.", "213.96 m\u00b2"),
                                         ("10\" / 12\"", "39.81\u00b0"), ("8:12", "33.69\u00b0"), ("ROOF PITCH 6/12", "ROOF PITCH 26.57\u00b0"), ("4 1/2 : 12", "20.56\u00b0"),
                                         ("6/12/23", "6/12/23"), ("SHEET 3/12", "SHEET 3/12")])
def test_a_line_written_in_millimetres(said, metric):
    assert in_millimetres(said) == metric


def test_feet_for_the_customer():
    assert [feet_and_inches(v) for v in (3810, 3822.7, 914.4, 203.2, 15.875, 0, 304.7)] == ["12'-6\"", "12'-6 1/2\"", "3'-0\"", '8"', '5/8"', '0"', "1'-0\""]


def test_a_metric_sheet_is_never_taken_for_one_in_feet():
    bearings = [f"{d}\u00b034'50\"" for d in range(20)] + ["34'50\""] * 20
    assert not drawn_in_feet(bearings)
    assert not drawn_in_feet(["SCALE 1:100", *["12'-6\""] * 20])
    assert drawn_in_feet(["SCALE 1/4\" = 1'-0\""]) and drawn_in_feet(["12'-6\""] * 8) and not drawn_in_feet(["12'-6\""] * 7)


def _sheet(words):
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    page.draw_line((100, 110), (370, 110))
    for at, text, turn in words:
        page.insert_text(at, text, fontsize=9, rotate=turn)
    return doc.tobytes()


def test_sizes_are_written_again_in_place_and_the_drawing_is_left_alone():
    source = _sheet([((220, 106), "15'-0\"", 0), ((60, 220), "12'-6\"", 90), ((100, 380), "SCALE: 1/4\" = 1'-0\"", 0), ((200, 200), "KITCHEN", 0)])
    made, changed = sheets_in_millimetres(source)
    before, after = fitz.open(stream=source, filetype="pdf")[0], fitz.open(stream=made, filetype="pdf")[0]
    assert changed == {0: {"sizes_written_in_mm": 3}}
    said = {w[4]: fitz.Rect(w[:4]) for w in after.get_text("words")}
    assert {"4572", "3810", "1:48", "KITCHEN"} <= set(said) and not any("'" in w for w in said)
    old = {w[4]: fitz.Rect(w[:4]) for w in before.get_text("words")}
    for was, now in (("15'-0\"", "4572"), ("12'-6\"", "3810")):
        a, b = (old[was].tl + old[was].br) / 2, (said[now].tl + said[now].br) / 2
        assert abs(a.x - b.x) < 1.5 and abs(a.y - b.y) < 1.5
    assert said["3810"].height > said["3810"].width and said["4572"].width > said["4572"].height
    assert [d["rect"] for d in before.get_drawings()] == [d["rect"] for d in after.get_drawings()]


def test_a_metric_set_comes_back_byte_for_byte():
    source = _sheet([((220, 106), "4572", 0), ((100, 380), "SCALE 1:100", 0)])
    made, changed = sheets_in_millimetres(source)
    assert made is source and changed == {}


def test_only_a_set_in_feet_has_american_scales():
    assert usual_scales((50, 100)) == (50, 100)
    with set_drawn_in_feet():
        assert 48 in usual_scales((50, 100)) and 100 not in usual_scales((50, 100))
    assert usual_scales((50, 100)) == (50, 100)


def test_a_sentence_keeps_its_own_units():
    said = "FASTENERS SHALL BE 8d COMMON NAILS @ 6\" O.C. ALONG PANEL"
    assert in_millimetres(said) == said


def test_the_other_sheets_of_a_set_in_feet_are_in_feet_and_one_number_is_not_a_door():
    doc = fitz.open()
    for words in (["SCALE: 1/4\" = 1'-0\"", "1850"], ["9'-1\""], ["SCALE 1:100", "9'-1\""]):
        page = doc.new_page()
        for i, text in enumerate(words):
            page.insert_text((60, 60 + 40 * i), text, fontsize=10)
    made, changed = sheets_in_millimetres(doc.tobytes())
    assert sorted(changed) == [0, 1]
    out = fitz.open(stream=made, filetype="pdf")
    assert "1850" in out[0].get_text() and out[1].get_text().split() == ["2769"] and "9'-1" in out[2].get_text()


def test_a_sliding_door_too_low_to_walk_through_is_not_a_size_in_feet():
    from pb_imperial_sheets import in_millimetres
    assert in_millimetres("6068 SGD") == "1829x2032 SGD"
    assert in_millimetres("2430 SGD") == "2430 SGD" and in_millimetres("2430 DH") == "711x914 DH"


def test_a_name_is_still_followed_by_its_area_once_the_area_is_in_square_metres():
    import fitz
    from pb_imperial_sheets import sheets_in_millimetres
    doc = fitz.open(); page = doc.new_page(width=600, height=400)
    page.insert_text((40, 40), "SCALE: 1/4\" = 1'-0\"")
    for n, (name, area) in enumerate((("PATIO", "112 SF"), ("PORCH", "36 SF"))):
        page.insert_text((40, 80 + 20 * n), name); page.insert_text((200, 80 + 20 * n), area)
    page.insert_text((40, 200), "GENERAL NOTES")
    payload, _ = sheets_in_millimetres(doc.tobytes())
    said = [t.strip() for t in fitz.open("pdf", payload)[0].get_text().splitlines()]
    assert said[said.index("PATIO") + 1] == "10.41 m\u00b2" and said[said.index("PORCH") + 1] == "3.34 m\u00b2"
    assert said.count("PATIO") == 1 and "GENERAL NOTES" in said
