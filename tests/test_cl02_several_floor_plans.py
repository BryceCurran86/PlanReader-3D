"""CL02: several floor plans on one sheet are each given a page, at their own scale, without moving a point."""
import fitz

from pb_sheet_drawing_isolation import find_floor_plans, on_original_pages, one_plan_per_page


def sheet(first_at=470, gap_line=False, second=True):
    doc = fitz.open()
    page = doc.new_page(width=1191, height=842)
    rows = [(80, 300, "FIRST FLOOR PLAN", "1:200", ("BED 1", "BED 2", "BATH"))] if second else []
    for x, w, title, scale, rooms in [(first_at, 480, "GROUND FLOOR PLAN", "1:100", ("KITCHEN", "LIVING", "LAUNDRY")), *rows]:
        step = w / 3
        page.draw_rect(fitz.Rect(x, 160, x + w, 500), width=2)
        for k, name in enumerate(rooms):
            page.draw_line((x + step * k, 160), (x + step * k, 500), width=2)
            page.insert_text((x + step * k + 12, 300), name, fontsize=9)
        page.insert_text((x + 40, 520), title, fontsize=11)
        page.insert_text((x + 40, 533), f"SCALE {scale}", fontsize=8)
    if gap_line:
        page.draw_line((380, 300), (first_at, 300), width=1)
    doc.new_page(width=1191, height=842).insert_text((100, 100), "ELEVATIONS", fontsize=11)
    return doc


def test_each_plan_gets_its_own_page_with_its_own_scale_and_the_lowest_storey_first():
    doc = sheet()
    plans = find_floor_plans(doc[0])
    assert [p["title"] for p in plans] == ["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"]
    data, holds = one_plan_per_page(doc.tobytes(), {0: plans})
    assert holds == {0: (0, 0), 2: (0, 1)}
    out = fitz.open(stream=data, filetype="pdf")
    assert len(out) == 3 and "ELEVATIONS" in out[1].get_text()
    ground, first = out[0].get_text(), out[2].get_text()
    assert "KITCHEN" in ground and "1:100" in ground and "BED 1" not in ground and "1:200" not in ground
    assert "BED 1" in first and "1:200" in first and "KITCHEN" not in first and "1:100" not in first
    single = sheet(second=False)
    alone = sorted(tuple(round(v, 1) for v in d["rect"]) for d in single[0].get_drawings())
    assert sorted(tuple(round(v, 1) for v in d["rect"]) for d in out[0].get_drawings()) == alone


def test_plans_that_touch_and_single_plans_are_left_alone():
    for doc in (sheet(gap_line=True), sheet(second=False)):
        assert find_floor_plans(doc[0]) is None


def test_reports_name_the_original_sheet():
    holds = {0: (0, 0), 2: (0, 1)}
    got = on_original_pages({"pages": [{"page_index": 2, "note": "Level 2 (PDF page 3)", "openings": 2}],
                             "floor_plan_page_index": 2, "page_indices": [1, 2], "source_page": 3}, holds)
    assert got == {"pages": [{"page_index": 0, "note": "Level 2 (PDF page 1)", "openings": 2}],
                   "floor_plan_page_index": 0, "page_indices": [1, 0], "source_page": 1}


def test_a_key_of_abbreviations_beside_two_titled_plans_is_not_a_third_plan():
    from pb_sheet_drawing_isolation import _PLAN_TITLE_RE, floor_plan_areas

    plans = [((100.0, 100.0, 400.0, 400.0), 3000), ((600.0, 100.0, 900.0, 400.0), 2500)]
    titles = [("floor_plan", "Ground Floor Plan (Units 1-4)", (100.0, 430.0, 250.0, 445.0)), ("floor_plan", "First Floor Plan (Units 1-4)", (600.0, 430.0, 750.0, 445.0))]
    rooms = [(150.0, 150.0), (250.0, 250.0), (650.0, 150.0), (750.0, 250.0), (1450.0, 120.0), (1450.0, 160.0)]
    key = ((1400.0, 100.0, 1500.0, 700.0), 300)
    assert len(floor_plan_areas([*plans, key], titles, rooms, 1600.0) or ()) == 2
    assert floor_plan_areas([*plans, (key[0], 2000)], titles, rooms, 1600.0) is None
    assert all(_PLAN_TITLE_RE.match(t) for t in ("Ground Floor Plan (Units 1-4)", "Roof Plan (Units 8-9)", "LEVEL ONE PLAN", "Lower Ground Floor Plan"))
    assert not any(_PLAN_TITLE_RE.match(t) for t in ("Ground Floor Slab Plan", "Existing Floor Plan", "Ground Floor Plan, Lower Ground Floor Plan"))


def test_a_roof_plan_beside_two_floor_plans_is_cleared_with_them():
    from pb_sheet_drawing_isolation import floor_plan_areas

    plans = [((100.0, 100.0, 400.0, 400.0), 3000), ((600.0, 100.0, 900.0, 400.0), 2500), ((1100.0, 100.0, 1400.0, 400.0), 600)]
    titles = [("floor_plan", "Ground Floor Plan", (100.0, 430.0, 250.0, 445.0)), ("floor_plan", "First Floor Plan", (600.0, 430.0, 750.0, 445.0)), ("roof_plan", "Roof Plan", (1100.0, 430.0, 1200.0, 445.0))]
    rooms = [(150.0, 150.0), (250.0, 250.0), (650.0, 150.0), (750.0, 250.0)]
    areas = floor_plan_areas(plans, titles, rooms, 1600.0)
    assert [a["title"] for a in areas] == ["Ground Floor Plan", "First Floor Plan"]
    assert all(a["other_drawings_pdf_pts"] == [[1100.0, 100.0, 1400.0, 400.0]] for a in areas)
