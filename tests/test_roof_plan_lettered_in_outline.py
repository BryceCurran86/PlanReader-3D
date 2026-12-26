"""A roof plan whose lettering is drawn as shapes, with its wall line in touching dash bits and a wall running up past the roof."""
import fitz
import pytest
from shapely.geometry import Polygon, box

from pb_residential_roof_plan_faces import _dashed_lines, _wall_line_outline, read_roof_plan, roof_over_house

MM = 100 * 25.4 / 72                                              # 1:100
K = MM / 1000.0


def _dashes(page, a, b):
    n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 7)
    u = ((b[0] - a[0]) / (7.0 * n), (b[1] - a[1]) / (7.0 * n))
    for i in range(n):
        at = [(a[0] + u[0] * (7 * i + t), a[1] + u[1] * (7 * i + t)) for t in (0, 2.2, 4.4)]
        page.draw_line(at[0], at[1], width=0.3)
        page.draw_line(at[1], at[2], width=0.3)


def _set(pitch_text=None):
    doc = fitz.open()
    floor, page = doc.new_page(width=842, height=595), doc.new_page(width=842, height=595)
    for x0, y0, x1, y1 in ((200, 100, 500, 300),):                # the roof stops at the inside of the bottom wall
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            page.draw_line(a, b, width=0.7)
    _dashes(page, (225, 125), (475, 125)), _dashes(page, (225, 125), (225, 300)), _dashes(page, (475, 125), (475, 300))
    page.draw_line((350, 250), (350, 200)), page.draw_line((350, 200), (346, 206)), page.draw_line((350, 200), (354, 206))
    page.insert_text((300, 560), "Roof Plan", fontsize=8)
    if pitch_text:
        page.insert_text((362, 225), pitch_text, fontsize=7)
    return doc


HOUSE = box(225, 125, 475, 307)                                   # on the floor plan's sheet, in the same place


def test_dash_bits_that_touch_are_one_dash():
    lines = {(0, 100): [(x + d, x + d + 2.2) for x in range(0, 70, 7) for d in (0, 2.2)]}
    assert _dashed_lines(lines) == [(0, 10.0, 0.0, 67.4)]


def test_a_pitch_printed_as_two_words():
    assert read_roof_plan(_set("5 DEGREE FALL")[1], mm_per_pt=MM)["faces"][0]["pitch_deg"] == 5.0


def test_the_pitch_is_read_from_the_picture_only_when_the_drawing_has_no_text():
    doc, asked = _set(), []
    words = lambda page: asked.append(page.number) or [("5 DEGREE", (370.0, 225.0))]
    assert read_roof_plan(doc[1], mm_per_pt=MM) is None
    assert read_roof_plan(doc[1], mm_per_pt=MM, read_picture=words)["faces"][0]["fall"] == "top" and asked == [1]
    assert read_roof_plan(_set("5 DEGREE")[1], mm_per_pt=MM, read_picture=words) and asked == [1]


def test_the_roof_is_laid_over_a_house_whose_wall_runs_up_past_it():
    got = roof_over_house(_set("5 DEGREE"), HOUSE, mm_per_pt=MM, pages=[0, 1], skip_page=0)
    assert got["laid_over_floor_plan"] and got["roof_plan_m2"] == pytest.approx(300 * 200 * K * K, rel=0.01)
    assert got["soffit_m2"] == pytest.approx((300 * 200 - 250 * 175) * K * K, rel=0.03)


def test_a_court_in_the_middle_of_the_house_is_not_under_its_wall_line():
    house = Polygon(box(0, 0, 10, 10).exterior.coords, [list(box(3, 3, 7, 7).exterior.coords)])
    assert _wall_line_outline(house, []).area == pytest.approx(84.0)


@pytest.mark.parametrize("reads,fall", [
    ([["22", "0", "FALL"], ["220"], ["22"], ["2"]], 22.0),          # the raised mark read as a nought, and a digit dropped
    ([["2"], ["2"], ["220"], ["2"], ["22"], ["22", "0"]], 22.0),
    ([["8", "FALL"], ["08"], ["8"], ["08"]], 8.0),
    ([["22.5"], ["22.5"], ["22"], ["225"]], 22.5),
    ([["50"], ["50"], ["5"]], 5.0),
    ([["100"], ["100"], ["10", "0"]], 10.0),
    ([["20"], ["20"], ["20"]], None),                               # 20 degrees, or 2 with its mark
    ([["22"], ["22"], ["27"], ["27"], ["22"]], None),
    ([["22"], ["22"]], None),
    ([["FALL"]], None),
])
def test_the_fall_several_close_reads_agree_on(reads, fall):
    from pb_residential_heights_ceilings import fall_read_from

    assert fall_read_from(reads) == fall


def _table(rows, title="ROOF DRAINAGE PLAN"):
    doc = fitz.open()
    doc.new_page(width=842, height=595), doc.new_page(width=842, height=595)
    doc[1].insert_text((600, 560), title, fontsize=8)
    for n, (figure, label) in enumerate(rows):
        doc[1].insert_text((40, 300 + 20 * n), figure, fontsize=7), doc[1].insert_text((90, 300 + 20 * n), label, fontsize=7)
    return doc


@pytest.mark.parametrize("rows,sloped,how", [
    ([("294.59", "Flat Roof Area (excluding gutter and slope factor) (m2)"), ("320.03", "Roof Surface Area (includes slope factor) (m2)")], 320.03, "surface"),
    ([("309.71", "Area of Roof (including 115mm Quad gutter) (m2)"), ("294.59", "Area of Roof (excluding 115mm Quad gutter) (m2)")], 320.03, "flat"),
    ([("", "FLAT ROOF AREA: 294.59m2")], 320.03, "flat"),
])
def test_the_roof_area_a_table_prints(rows, sloped, how):
    from pb_residential_roof_plan_faces import printed_roof_area

    got = printed_roof_area(_table(rows), house_m2=254.0, pages=[0, 1], skip_page=0, pitch_deg=23.0)
    assert got["printed"] == how and got["sloped_m2"] == pytest.approx(sloped, abs=0.02)
    assert printed_roof_area(_table(rows), house_m2=120.0, pages=[0, 1], skip_page=0, pitch_deg=23.0) is None      # another house's


def test_a_roof_area_with_the_gutter_in_it_is_not_taken():
    from pb_residential_roof_plan_faces import printed_roof_area

    assert printed_roof_area(_table([("309.71", "Area of Roof (including 115mm Quad gutter) (m2)")]), house_m2=254.0, pages=[0, 1], skip_page=0, pitch_deg=23.0) is None


def test_the_reading_that_agrees_with_the_printed_slope_areas_wins(monkeypatch):
    """A wrong, bigger reading whose flat area happens to equal the printed slope areas must not beat the right one."""
    import math

    import pb_residential_roof_plan_faces as faces
    from shapely.geometry import box

    doc = fitz.open()
    doc.new_page(width=842, height=595), doc.new_page(width=842, height=595)
    doc[1].insert_text((600, 560), "ROOF PLAN", fontsize=8)
    mm = 35.277778
    k = mm / 1000.0
    c = math.cos(math.radians(22.5))

    def reading(wide, deep):
        x, y = 300.0, 200.0
        half = deep / 2 / k
        both = [box(x, y, x + wide / k, y + half), box(x, y + half, x + wide / k, y + 2 * half)]
        return {"faces": [{"shape": b, "pitch_deg": 22.5, "fall": f} for b, f in zip(both, ("top", "bottom"))], "dashed": [], "printed_all": [],
                "printed_by_slope_m2": 160.0, "sloped_m2": wide * deep / c, "mm_per_pt": mm, "drawn_as": "lines"}

    right, wrong = reading(14.0, 160.0 * c / 14.0), reading(14.0, 160.0 / 14.0)
    house = box(0, 0, 13.0 / k, 10.0 / k)
    for order in ((right, wrong), (wrong, right)):
        monkeypatch.setattr(faces, "roof_plan_readings", lambda *a, _o=order, **q: iter(_o))
        got = faces.roof_over_house(doc, house, mm_per_pt=mm, pages=[0, 1], skip_page=0)
        assert got["sloped_m2"] == pytest.approx(160.0, abs=1.5)


def _slopes_sheet(labels, title="UNIT 2 - ROOF PLAN"):
    doc = fitz.open()
    doc.new_page(width=842, height=595), doc.new_page(width=842, height=595)
    doc[1].insert_text((600, 560), title, fontsize=8)
    for x, y, pitch, area in labels:
        if pitch:
            doc[1].insert_text((x, y), pitch, fontsize=7)
        if area:
            doc[1].insert_text((x, y + 9), area, fontsize=7)
    return doc


def test_a_roof_plan_that_prints_an_area_on_every_slope_gives_their_sum():
    from pb_residential_roof_plan_faces import printed_roof_area

    labels = [(300, 200, "22.50°", "40.00m²"), (200, 260, "22.50°", "21.62m²"), (260, 250, "22.50°", "9.86m²"), (420, 270, "22.50°", "25.50m²"), (300, 340, "22.50°", "61.62m²")]
    got = printed_roof_area(_slopes_sheet(labels), house_m2=130.0, pages=[0, 1], skip_page=0, pitch_deg=None)
    assert got["printed"] == "slopes" and got["sloped_m2"] == pytest.approx(158.6)


@pytest.mark.parametrize("labels", [
    [(300, 200, "22.50°", "40.00m²"), (200, 260, "22.50°", None)],                       # a slope without its area
    [(300, 200, "22.50°", "40.00m²"), (200, 260, "22.50°", "21.62m²"), (500, 400, None, "61.62m²")],     # an area with no pitch
])
def test_slope_areas_are_used_only_when_every_slope_has_one(labels):
    from pb_residential_roof_plan_faces import printed_roof_area

    assert printed_roof_area(_slopes_sheet(labels), house_m2=40.0, pages=[0, 1], skip_page=0, pitch_deg=None) is None


def test_a_sheet_with_two_units_roofs_is_not_added_up_as_one():
    from pb_residential_roof_plan_faces import printed_roof_area

    doc = _slopes_sheet([(200, 200, "3.00°", "111.72m²"), (600, 200, "3.00°", "111.72m²")], title="ROOF PLAN - UNIT 1 & UNIT 2")
    doc[1].insert_text((200, 300), "Unit 1", fontsize=7), doc[1].insert_text((600, 300), "Unit 2", fontsize=7)
    assert printed_roof_area(doc, house_m2=105.0, pages=[0, 1], skip_page=0, pitch_deg=None) is None


def test_slope_areas_far_bigger_than_the_house_are_not_its_roof():
    from pb_residential_roof_plan_faces import printed_roof_area

    labels = [(300, 200, "3.00°", "111.72m²"), (500, 200, "3.00°", "111.72m²")]
    assert printed_roof_area(_slopes_sheet(labels), house_m2=105.0, pages=[0, 1], skip_page=0, pitch_deg=None) is None
