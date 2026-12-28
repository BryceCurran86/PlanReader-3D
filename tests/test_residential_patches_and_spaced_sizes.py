"""Walls drawn whole under white patches, and sizes written with a space for the thousands."""
from types import SimpleNamespace

import fitz

from pb_residential_drawn_over import whole_plan_as_seen
from pb_residential_scale_chains import check_scale_against_chains, with_spaced_thousands

MM = 25.4 / 72.0 * 100.0


def _line(a, b, width=0.7, color=(0.0, 0.0, 0.0)):
    return {"color": color, "fill": None, "width": width, "rect": fitz.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]) + 0.01, max(a[1], b[1]) + 0.01),
            "items": [("l", fitz.Point(*a), fitz.Point(*b))]}


def _patch(x0, y0, x1, y1):
    """As a CAD program paints a solid: two triangles in one path."""
    p = [fitz.Point(x1, y1), fitz.Point(x1, y0), fitz.Point(x0, y1), fitz.Point(x0, y0)]
    order = (0, 1, 2), (1, 2, 3)
    return {"color": None, "fill": (1.0, 1.0, 1.0), "fill_opacity": 1.0, "width": 0.0, "rect": fitz.Rect(x0, y0, x1, y1),
            "items": [("l", p[t[k]], p[t[(k + 1) % 3]]) for t in order for k in range(3)]}


def _sheet(doors=3, words=()):
    drawings = [_line((0, 100), (400, 100)), _line((0, 102), (400, 102))]
    swings = []
    for k in range(doors):
        x = 40 + 100 * k
        drawings.append(_patch(x, 99.6, x + 24, 102.4))
        swings.append(SimpleNamespace(centre=(x + 0.5, 100.0), radius_pt=23.0))
    return drawings, swings


def _left(drawings):
    return sorted((round(i[1].x), round(i[2].x)) for d in drawings if d["color"] for i in d["items"] if abs(i[1].y - 100) < 0.1)


def test_walls_under_white_patches_are_cut_where_doors_hang():
    drawings, swings = _sheet()
    seen = whole_plan_as_seen(drawings, swings, (), mm_per_pt=MM)
    assert len(seen) == len(drawings) and _left(seen) == [(0, 40), (64, 140), (164, 240), (264, 400)]


def test_patches_without_doors_or_behind_words_cut_nothing():
    drawings, swings = _sheet()
    assert whole_plan_as_seen(drawings, [], (), mm_per_pt=MM) is None
    assert whole_plan_as_seen(drawings, swings, [(40, 99, 64, 103, "BED"), (140, 99, 164, 103, "BED")], mm_per_pt=MM) is None
    drawings, swings = _sheet(doors=2)
    assert whole_plan_as_seen(drawings, swings, (), mm_per_pt=MM) is None


def _spaced(values, y=50.0, x=10.0):
    words, at = [], x
    for v in values:
        long = v / MM
        head, tail = str(v // 1000), f"{v % 1000:03d}"
        mid = at + long / 2
        words += [(head, (mid - 8, y - 7, mid - 4, y)), (tail, (mid - 2, y - 7, mid + 8, y))]
        at += long
    return words


def test_sizes_with_a_space_for_the_thousands_are_one_number():
    words = _spaced([3500, 2830, 1780, 5030, 1000, 14390])
    assert [t for t, _b in with_spaced_thousands(words)] == ["3500", "2830", "1780", "5030", "1000", "14390"]
    assert with_spaced_thousands(words[:8]) == [(t, tuple(map(float, b))) for t, b in words[:8]]            # four could be chance
    apart = [("90", (0, 0, 8, 7)), ("910", (10, 0, 22, 7))] * 8
    assert all(t in ("90", "910") for t, _b in with_spaced_thousands(apart))


def test_the_box_a_number_stands_in_is_not_its_ticks():
    drawings, words, x = [], [], 10.0
    for y in (50.0, 90.0):
        x = 10.0
        for v in (3500, 2830, 4780):
            long = v / MM
            drawings += [_line((x, y + 1), (x + long, y + 1), 0.2), _line((x, y - 3), (x, y + 5), 0.2), _line((x + long, y - 3), (x + long, y + 5), 0.2)]
            mid = x + long / 2
            words.append((str(v), (mid - 9, y - 7, mid + 9, y + 0.5)))
            for a, b in (((mid - 9.5, y - 7.2), (mid + 9.5, y - 7.2)), ((mid - 9.5, y + 2), (mid + 9.5, y + 2)), ((mid - 9.5, y - 7.2), (mid - 9.5, y + 2)), ((mid + 9.5, y - 7.2), (mid + 9.5, y + 2))):
                drawings.append(_line(a, b, 0.1))
            x += long
    checked = check_scale_against_chains(words, drawings, MM)
    assert checked["agreeing_intervals"] == checked["intervals_measured"] == 6


def _chain(values, short, across=False):
    drawings, words, at = [], [], 20.0
    for k, v in enumerate(values):
        long, at_level = v / MM, 60.0 + 40.0 * (k % 2)
        a, b, mid = at + short / 2, at + long - short / 2, at + long / 2
        turn = (lambda x, y: (y, x)) if across else (lambda x, y: (x, y))
        drawings.append(_line(turn(a, at_level), turn(b, at_level), 0.2))
        x0, y0, x1, y1 = mid - 7, at_level - 8, mid + 7, at_level - 2
        words.append((str(v), (y0, x0, y1, x1) if across else (x0, y0, x1, y1)))
        at += long + 6.0
    return drawings, words


def test_dimension_lines_that_stop_at_their_arrowheads_are_taken_out_to_the_points():
    from pb_residential_scale_chains import scale_from_chains

    level, down = [2400, 3100, 5500, 1850, 4290, 6150, 2900], [3300, 4000, 7250, 2110, 5800, 1990, 9000]
    for short in (0.0, 17.0):
        (a, wa), (b, wb) = _chain(level, short), _chain(down, short, across=True)
        got = scale_from_chains(wa + wb, a + b)
        assert got and abs(got["mm_per_pt"] / MM - 1.0) < 0.002, short
    # lines that are wrong by all sorts of amounts prove nothing
    (a, wa), (b, wb) = _chain(level, 17.0), _chain(down, 17.0, across=True)
    a = [_line((d["rect"].x0 + 3 * k, d["rect"].y0), (d["rect"].x1, d["rect"].y0), 0.2) for k, d in enumerate(a)]
    b = [_line((d["rect"].x0, d["rect"].y0 + 4 * k), (d["rect"].x0, d["rect"].y1), 0.2) for k, d in enumerate(b)]
    assert scale_from_chains(wa + wb, a + b) is None


def test_a_room_sized_from_the_dimension_lines_is_not_the_room_again():
    from pb_residential_room_cells import without_rooms_figured_twice

    box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    figured = {"region_id": "outlined-figured-1", "labels": ["FAMILY"], "role": "named_region", "polygon_pdf_pts": box(0, 0, 100, 100)}
    traced = {"region_id": "outlined-region-1", "labels": ["FAMILY", "DINING"], "role": "named_region", "polygon_pdf_pts": box(0, 200, 100, 400)}
    porch = {"region_id": "outlined-figured-2", "labels": ["PORCH"], "role": "named_region", "polygon_pdf_pts": box(0, 420, 60, 460)}
    names, words = [("FAMILY", 50.0, 300.0)], [(40, 295, 60, 305, "FAMILY")]
    assert [r["region_id"] for r in without_rooms_figured_twice([figured, traced, porch], names, words)] == ["outlined-region-1", "outlined-figured-2"]
    two = [*names, ("FAMILY", 50.0, 50.0)]
    assert len(without_rooms_figured_twice([figured, traced, porch], two, [*words, (40, 45, 60, 55, "FAMILY")])) == 3


def _set_with_a_drawing_list(own_titles):
    doc = fitz.open()
    for title in own_titles:
        page = doc.new_page(width=1190, height=842)
        for k, name in enumerate(("SITE PLAN", "PROPOSED FLOOR PLAN", "PROPOSED ELEVATIONS", "ROOF PLAN", "WINDOW SCHEDULE")):
            page.insert_text((900, 100 + 14 * k), name, fontsize=8)
        page.insert_text((60, 780), title, fontsize=16)
    return doc


def test_a_drawing_list_on_every_sheet_makes_no_floor_plans():
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, SourceFloorPlanPageDecision, _without_the_drawing_list

    called = lambda n: tuple(SourceFloorPlanPageDecision(i, FLOOR_PLAN, "floor_plan_f07_viewport", "DRAWING INDEX", ()) for i in range(n))
    doc = _set_with_a_drawing_list(["PROPOSED SITE PLAN", "OUTBUILDING FLOOR PLAN", "NORTH ELEVATION", "SCHEDULES"])
    after = _without_the_drawing_list(doc, called(4))
    assert [d.page_index for d in after if d.classification == FLOOR_PLAN] == [1] and after[1].title == "OUTBUILDING FLOOR PLAN"
    assert after[2].sheet_role == "elevation"
    two = _set_with_a_drawing_list(["PROPOSED SITE PLAN", "NORTH ELEVATION"])
    assert _without_the_drawing_list(two, called(2)) == called(2)                      # two sheets are too few to call it a list


def test_a_sheet_of_area_sums_repeats_floors_that_have_their_own_sheet():
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, SourceFloorPlanPageDecision, _without_the_drawing_list

    doc = fitz.open()
    for titles in (["GROUND FLOOR PLAN"], ["FIRST FLOOR PLAN"], ["GROUND FLOOR PLAN", "FIRST FLOOR PLAN", "SITE CALCULATION PLAN"]):
        page = doc.new_page(width=1190, height=842)
        for k, name in enumerate(titles):
            page.insert_text((60, 300 + 200 * k), name, fontsize=14)
    called = tuple(SourceFloorPlanPageDecision(i, FLOOR_PLAN, "floor_plan_bound_title", "x", ("floor_plan",)) for i in range(3))
    assert [d.page_index for d in _without_the_drawing_list(doc, called) if d.classification == FLOOR_PLAN] == [0, 1]
    doc.delete_page(1)
    assert all(d.classification == FLOOR_PLAN for d in _without_the_drawing_list(doc, called[:2]))     # the only sheet with a first floor stays


def test_a_room_name_that_is_one_line_of_a_note_names_no_room():
    import re

    from pb_residential_room_cells import names_inside_a_note, printed_room_names

    doc = fitz.open()
    page = doc.new_page()
    for y, text in ((100, "GUEST"), (200, "BALCONY"), (207, "DRAINAGE"), (300, "REFER TO"), (307, "KITCHEN"), (400, "BALCONY"), (440, "DRAINAGE")):
        page.insert_text((60, y), text, fontsize=6)
    words, rooms = page.get_text("words"), re.compile(r"\b(?:GUEST|BALCONY|KITCHEN)\b", re.IGNORECASE)
    assert len(names_inside_a_note(words, rooms)) == 2
    assert [(n, round(y, -2)) for n, _x, y in printed_room_names(words, rooms)] == [("GUEST", 100), ("BALCONY", 400)]


def test_the_width_printed_in_a_tags_own_line():
    from pb_residential_wall_gap_openings import widths_in_the_tags_line

    line = lambda text: [(0, 0, 5, 5, t) for t in text.split()]
    plan = line("W01 - 600 x 2400 W02 - 1500 x 1800 D01 - 2100 x 3600 D02 2100x820")
    assert widths_in_the_tags_line(plan) == {"W01": 2400.0, "W02": 1800.0, "D01": 3600.0, "D02": 820.0}
    assert widths_in_the_tags_line(line("D01 820 x 2100 D02 720 x 2100 W01 900 x 600")) == {"D01": 820.0, "D02": 720.0, "W01": 900.0}
    assert widths_in_the_tags_line(line("W01 - 600 x 2400 W02 - 1500 x 1800 W03 900 x 900")) == {}      # no door to tell height from width
    assert widths_in_the_tags_line(line("D01 2100 x 2400 D02 2100 x 2100 W01 600 x 900")) == {}


def test_a_framed_note_and_a_space_only_a_dimension_line_names_are_no_rooms():
    from pb_residential_room_cells import without_boxes_of_notes

    box = lambda n, *b, m2=5.0: {"region_id": n, "labels": ["X"], "area_m2": m2, "polygon_pdf_pts": [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]}
    line = lambda text, x, y, n: [(x + 30 * i, y, x + 30 * i + 28, y + 6, w, n, 0, i) for i, w in enumerate(text.split())]
    words = [*line("KITCHEN NOTE:", 10, 10, 1), *line("DIMENSIONS ARE APPROX", 10, 20, 2), *line("REFER TO MAKER", 10, 30, 3),
             *line("ROBE", 300, 300, 4), *line("900", 300, 292, 5), *line("BATH", 300, 500, 6)]
    note, kitchen = box("wall-cell-region-1", 0, 0, 120, 40), box("outlined-region-1", 0, 0, 120, 40, m2=30.0)
    beyond, bath = box("gap-closed-region-1", 280, 280, 380, 400), box("gap-closed-region-2", 280, 480, 380, 560)
    names = [("ROBE", 314.0, 303.0), ("BATH", 314.0, 503.0)]
    assert [r["region_id"] for r in without_boxes_of_notes([note, kitchen, beyond, bath], names, words)] == ["outlined-region-1", "gap-closed-region-2"]


def test_a_white_picture_over_a_wall_is_a_patch_and_what_is_drawn_after_it_stays():
    import fitz

    from pb_residential_drawn_over import white_pictures

    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.draw_line((50, 100), (350, 100), width=0.8)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 14), 0)
    pix.clear_with(255)
    page.insert_image(fitz.Rect(100, 99, 125, 102.5), pixmap=pix)
    page.draw_line((100, 101), (125, 101), width=0.2)
    pix.clear_with(120)
    page.insert_image(fitz.Rect(200, 99, 225, 102.5), pixmap=pix)
    page = fitz.open(stream=doc.tobytes(), filetype="pdf")[0]
    (at, shape), = white_pictures(page, mm_per_pt=35.28)
    assert [round(v) for v in shape.bounds] == [100, 99, 125, 102]
    before, after = [d["seqno"] for d in page.get_drawings()]
    assert before < at < after


def test_a_patch_with_the_doors_own_width_on_it_is_still_an_opening():
    from types import SimpleNamespace

    import fitz

    from pb_residential_drawn_over import whole_plan_as_seen

    line = lambda *p: {"items": [("l", fitz.Point(p[0], p[1]), fitz.Point(p[2], p[3]))], "color": (0, 0, 0), "fill": None, "rect": fitz.Rect(min(p[0], p[2]), min(p[1], p[3]), max(p[0], p[2]) + 0.1, max(p[1], p[3]) + 0.1)}
    drawings = [line(0, 100, 400, 100), line(0, 103, 400, 103)]
    drawings += [{"items": [("re", fitz.Rect(x, 99.6, x + 27, 103.4), 1)], "color": None, "fill": (1, 1, 1), "rect": fitz.Rect(x, 99.6, x + 27, 103.4)} for x in (50, 150, 250)]
    swings = [SimpleNamespace(centre=(x + 1.0, 103.0), radius_pt=24.6) for x in (50, 150, 250)]
    named = lambda text: [(x + 8, 100, x + 18, 103, text) for x in (50, 150, 250)]
    assert whole_plan_as_seen(drawings, swings, named("870"), mm_per_pt=35.28) is not None
    assert whole_plan_as_seen(drawings, swings, named("HALL"), mm_per_pt=35.28) is None
    assert whole_plan_as_seen(drawings, swings, named("2400"), mm_per_pt=35.28) is None


def test_a_patch_with_a_door_width_and_no_opening_read_is_that_door():
    import fitz

    from pb_residential_drawn_over import doors_named_on_their_patch

    line = lambda *p: {"items": [("l", fitz.Point(p[0], p[1]), fitz.Point(p[2], p[3]))], "color": (0, 0, 0), "fill": None}
    patch = lambda x: {"items": [("re", fitz.Rect(x, 99.6, x + 27, 103.4), 1)], "color": None, "fill": (1, 1, 1)}
    leaf = {"items": [("re", fitz.Rect(28, 101, 52, 102), 1)], "color": (0, 0, 0), "fill": None}
    drawings = [line(0, 100, 400, 100), line(0, 103, 400, 103), patch(50), patch(150), patch(250), leaf]
    words = [(58, 100, 68, 103, "870"), (158, 100, 168, 103, "870"), (258, 100, 268, 103, "NOTE")]
    slider, door = doors_named_on_their_patch(drawings, words, [], mm_per_pt=35.28)
    assert (slider["opening_category"], slider["printed_width_mm"]) == ("cavity_slider", 870.0) and door["opening_category"] == "door"
    assert [round(o["bounds_pdf_pts"][0]) for o in doors_named_on_their_patch(drawings, words, [[151, 100, 176, 103]], mm_per_pt=35.28)] == [50]
    assert doors_named_on_their_patch(drawings[2:], words, [], mm_per_pt=35.28) == []                 # no wall under it
