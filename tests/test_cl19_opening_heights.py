"""CL14/CL19: opening heights read from the elevation or schedule that draws the opening, never assumed."""
import fitz
from shapely.geometry import box

from pb_residential_opening_heights import drawn_frames, heights_from_elevations, heights_from_schedule, read_schedule

MM = 20.0
RING = box(100, 100, 500, 400)


def op(oid, x0, x1, y=400, **kw):
    return {"opening_id": oid, "bounds_pdf_pts": [x0, y - 6, x1, y], "geometric_width_mm": (x1 - x0) * MM, "wall_location": "external", **kw}


def storey(page, ops, level=0):
    return {"page_index": page, "mm_per_pt": MM, "openings": ops, "ring": RING, "level": level, "shift": (0.0, 0.0)}


def sheet(frames, page=5, **kw):
    return {"page_index": page, "frames": frames, "tokens": [], **kw}


def frame(x0, x1, top, height_mm):
    return (x0, top, x1, top + height_mm / MM)


SOUTH = [op("a", 120, 150), op("b", 200, 290), op("c", 400, 430)]
DRAWN = [frame(620, 650, 50, 1000), frame(700, 790, 50, 1400), frame(900, 930, 50, 600)]


def heights(found):
    return {k[1]: v["height_mm"] for k, v in found.items()}


def test_wall_matches_the_elevation_by_widths_and_spacing():
    assert heights(heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN)])) == {"a": 1000.0, "b": 1400.0, "c": 600.0}


def test_north_wall_is_seen_the_other_way_round():
    north = [op("a", 120, 150, 106), op("b", 200, 290, 106), op("c", 400, 430, 106)]
    drawn = [frame(1000 - 150, 1000 - 120, 50, 1000), frame(1000 - 290, 1000 - 200, 50, 1400), frame(570, 600, 50, 600)]
    assert heights(heights_from_elevations([storey(0, north)], [sheet(drawn)])) == {"a": 1000.0, "b": 1400.0, "c": 600.0}
    assert "c" not in heights(heights_from_elevations([storey(0, north)], [sheet(DRAWN)]))


def test_window_drawn_a_little_off_its_plan_place():
    drawn = [DRAWN[0], frame(708, 798, 50, 1400), DRAWN[2]]                # 160 mm out
    assert heights(heights_from_elevations([storey(0, SOUTH)], [sheet(drawn)])) == {"a": 1000.0, "b": 1400.0, "c": 600.0}
    drawn[1] = frame(715, 805, 50, 1400)                                  # 300 mm out: a window between the two is unexplained
    assert heights_from_elevations([storey(0, SOUTH)], [sheet(drawn)]) == {}


def test_one_window_alone_sets_nothing():
    assert heights_from_elevations([storey(0, SOUTH[:1])], [sheet(DRAWN)]) == {}


def test_two_elevations_that_fit_equally_set_nothing():
    other = [frame(f[0], f[2], 50, 800) for f in DRAWN]
    assert heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN, 5), sheet(other, 6)]) == {}


def test_storeys_take_their_own_row():
    up = [op("a", 120, 150), op("u", 300, 390)]
    drawn = DRAWN + [frame(620, 650, -100, 500), frame(800, 890, -100, 1800)]
    found = heights_from_elevations([storey(0, SOUTH), storey(1, up, 1)], [sheet(drawn)])
    assert (found[(0, "a")]["height_mm"], found[(1, "a")]["height_mm"], found[(1, "u")]["height_mm"]) == (1000.0, 500.0, 1800.0)
    # one frame where two storeys each have a window: whose it is cannot be told
    found = heights_from_elevations([storey(0, SOUTH), storey(1, up, 1)], [sheet(DRAWN + [frame(800, 890, -100, 1800)])])
    assert (0, "a") not in found and (1, "a") not in found and found[(1, "u")]["height_mm"] == 1800.0


def test_size_code_that_disagrees_drops_the_height():
    tokens = [("DS1815", (720, 125, 770, 133)), ("DS1006", (621, 103, 649, 110))]
    found = heights(heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN, tokens=tokens)]))
    assert found == {"a": 1000.0, "c": 600.0}


def test_untitled_sheet_needs_three_places():
    assert heights_from_elevations([storey(0, SOUTH[:2])], [sheet(DRAWN, named=False)]) == {}
    assert len(heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN, named=False)])) == 3


def schedule_page():
    page = fitz.open().new_page(width=800, height=400)
    tokens = []
    for x, tag, w, h, other in ((50, "W1", 900, 2400, "W2"), (200, "SD1", 2000, 2400, None), (400, "W4", 900, 1440, None), (520, "W6", 2300, 700, None)):
        r = fitz.Rect(x, 60, x + w / 20, 60 + h / 20)
        page.draw_rect(r, width=0.5)
        mid, side = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        tokens += [(str(w), (mid - 8, 40, mid + 8, 48)), (str(h), (x - 20, side - 8, x - 12, side + 8)), (tag, (x, r.y1 + 12, x + 14, r.y1 + 20))]
        if other:
            tokens.append((other, (x, r.y1 + 22, x + 14, r.y1 + 30)))
    return page.get_drawings(), tokens


def test_schedule_gives_the_printed_size_of_each_tag():
    rows, unread = read_schedule(*schedule_page())
    assert {t: (r["width_mm"], r["height_mm"]) for t, r in rows.items()} == {
        "W1": (900.0, 2400.0), "W2": (900.0, 2400.0), "SD1": (2000.0, 2400.0), "W4": (900.0, 1440.0), "W6": (2300.0, 700.0)}
    assert unread == []


def test_schedule_heights_by_tag_and_by_width():
    drawings, tokens = schedule_page()
    rows, unread = read_schedule(drawings, tokens)
    ops = [op("t", 100, 145, label="W4"), op("wide", 200, 300), op("either", 320, 365), op("wrong", 400, 500, label="W6")]
    found = heights(heights_from_schedule(ops, rows, page_index=0, schedule_page_index=9, unread=unread))
    assert found == {"t": 1440.0, "wide": 2400.0, "either": 2400.0}       # W4 is placed, so only W1 and W2 are left at 900
    found = heights(heights_from_schedule(ops[1:3], rows, page_index=0, schedule_page_index=9, unread=unread))
    assert found == {"wide": 2400.0}                                      # 900 wide could be 2400 or 1440 high
    rows, unread = read_schedule(drawings, [t for t in tokens if t[0] != "W4"])
    assert unread == [] and any(t.startswith("#") for t in rows)          # its sizes are printed, so it still counts as one of the 900s
    assert heights(heights_from_schedule(ops[1:3], rows, page_index=0, schedule_page_index=9, unread=unread)) == {"wide": 2400.0}


def test_misread_tag_letter_is_the_one_scheduled():
    rows, unread = read_schedule(*schedule_page())
    rows["W5"] = rows.pop("W2")
    ops = [op("x", 320, 365)]
    words = [(330, 405, 340, 412, "WS")]
    found = heights_from_schedule(ops, rows, page_index=0, schedule_page_index=9, words=words, unread=unread)
    assert found[(0, "x")]["schedule_tag"] == "W5"


def test_frames_are_closed_rectangles():
    page = fitz.open().new_page()
    page.draw_rect(fitz.Rect(50, 50, 100, 120))
    page.draw_line((200, 50), (260, 50))
    page.draw_line((200, 50), (200, 120))
    page.draw_line((200, 120), (260, 120))
    assert drawn_frames(page.get_drawings(), MM) == [(50.0, 50.0, 100.0, 120.0)]


def test_outline_stored_as_four_corners_is_a_frame():
    q = fitz.Quad((303.8, 583.3), (303.8, 572.0), (252.7, 583.3), (252.7, 572.0))      # turned, as some CAD writes it
    assert drawn_frames([{"type": "s", "items": [("qu", q)]}], 35.28) == [(252.7, 572.0, 303.8, 583.3)]


def test_section_on_the_same_sheet_does_not_confuse_the_row():
    above = frame(700, 790, -300, 2000)                                    # a section window at the same place across
    assert heights(heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN + [above])])) == {"a": 1000.0, "b": 1400.0, "c": 600.0}
    everywhere = [frame(f[0], f[2], -300, 2000) for f in DRAWN]            # both views fit every window: neither is chosen
    assert heights_from_elevations([storey(0, SOUTH)], [sheet(DRAWN + everywhere)]) == {}


def test_a_door_does_not_take_the_height_of_a_window_of_its_width():
    row = {"width_mm": 900.0, "height_mm": 1500.0, "frame_pdf_pts": [0, 0, 1, 1], "tags_on_frame": 1}
    ops = [dict(op("a", 100, 145), geometric_width_mm=900.0, opening_category=kind) for kind in ("door", "window")]
    got = [heights_from_schedule([o], {"W9": row}, page_index=0, schedule_page_index=9) for o in ops]
    assert got[0] == {} and len(got[1]) == 1


def door_schedule_page(tmp_path):
    """A plan and an untitled door schedule with each width under its door, as some offices draw it."""
    doc = fitz.open()
    doc.new_page(width=800, height=400)
    page = doc.new_page(width=800, height=400)
    page.insert_text((20, 20), "Unit 1 Door Schedule", fontsize=8)
    for k in range(12):
        page.insert_text((20, 250 + 10 * k), "a note of many words that fills the sheet with native text so it is not read as a picture " * 2, fontsize=5)
    for k, width in enumerate((870, 870, 820)):
        x, r = 80 + 150 * k, None
        r = fitz.Rect(x, 60, x + width / 20, 60 + 2040 / 20)
        page.draw_rect(r, width=0.5)
        page.insert_text(((r.x0 + r.x1) / 2 - 4, r.y1 + 12), str(width), fontsize=5)
        page.insert_text((r.x1 + 14, 110), "2,040", fontsize=5, rotate=90)
        page.insert_text((r.x0 + 10, r.y1 + 40), f"ID-0{k + 1}", fontsize=5)
    doc.save(tmp_path / "doors.pdf")
    return str(tmp_path / "doors.pdf")


def test_a_gap_with_the_tag_of_a_scheduled_door_is_that_door(tmp_path):
    from pb_residential_opening_heights import OpeningHeightReader

    reader = OpeningHeightReader(door_schedule_page(tmp_path), [], {}, {"sheets": [
        {"page_index": 0, "classification": "floor_plan"}, {"page_index": 1, "classification": "unproven", "title": None}]})
    gap = {"opening_id": "a", "opening_category": "open_passage", "wall_location": "internal", "geometric_width_mm": 928.0, "printed_width_mm": 870.0,
           "bounds_pdf_pts": [100, 100, 126, 103]}
    got = reader(0, [gap, dict(gap, opening_id="b", bounds_pdf_pts=[500, 100, 526, 103])], [(104, 88, 122, 95, "ID-02")])
    assert set(got) == {"a"} and (got["a"]["height_mm"], got["a"]["schedule_tag"], got["a"]["opening_category"]) == (2040.0, "ID02", "door")


def test_a_size_printed_beside_an_opening_gives_its_height():
    from pb_residential_opening_heights import heights_printed_beside, is_a_framed_leaf

    at = lambda oid, width, x, kind="window": {"opening_id": oid, "geometric_width_mm": width, "opening_category": kind, "bounds_pdf_pts": [x, 100, x + 50, 106]}
    words = [(100, 112, 140, 120, "1,800-900"), (300, 112, 340, 120, "1,800-900"), (500, 112, 540, 120, "1500-600"), (700, 112, 740, 120, "900-2100"),
             (900, 112, 940, 120, "870-1200")]
    ops = [at("a", 1800.0, 95), at("b", 2400.0, 295), at("c", 1505.0, 495), at("d", 900.0, 695, "door"), at("e", 870.0, 895, "door")]
    got = heights_printed_beside(ops, words, page_index=0)
    assert {k: v["height_mm"] for k, v in got.items()} == {"a": 900.0, "c": 600.0, "d": 2100.0}       # not b's width, and no door is 1200 high
    assert heights_printed_beside(ops[:2], words, page_index=0) == {}                               # one match may be a bench
    gap = {"opening_category": "open_passage", "printed_width_mm": 870.0, "geometric_width_mm": 928.0}
    assert is_a_framed_leaf(gap)
    assert not is_a_framed_leaf(dict(gap, geometric_width_mm=870.0)) and not is_a_framed_leaf(dict(gap, printed_width_mm=1200.0, geometric_width_mm=1250.0))


def test_a_size_printed_in_two_lines_beside_its_tag_is_one_size():
    from pb_residential_opening_heights import _stacked_sizes, heights_printed_beside

    upright = lambda x, y, a, b: [(x, y, x + 12, y + 7, a), (x, y + 8, x + 12, y + 15, b)]
    turned = lambda x, y, a, b: [(x, y, x + 7, y + 12, a), (x + 8, y, x + 15, y + 12, b)]
    words = [*upright(110, 136, "1,810", "1,200"), *turned(310, 136, "1,810", "900"), *upright(510, 136, "2,410", "1,200")]
    assert [s for s, _b in _stacked_sizes(words)] == [[1810.0, 1200.0], [1810.0, 900.0], [2410.0, 1200.0]]
    assert _stacked_sizes([(100, 100, 112, 107, "1,810"), (130, 100, 142, 107, "1,200")]) == []              # a string of sizes along a wall
    assert _stacked_sizes([(100, 100 + 8 * i, 112, 107 + 8 * i, v) for i, v in enumerate(("1,810", "1,200", "2,040"))]) == []
    ops = [{"opening_id": i, "geometric_width_mm": w, "opening_category": "window", "bounds_pdf_pts": [x, 100, x + 50, 106]}
           for i, w, x in (("a", 1810.0, 95), ("b", 1810.0, 295), ("c", 2410.0, 495))]
    got = heights_printed_beside(ops, words, page_index=0)
    assert {k: v["height_mm"] for k, v in got.items()} == {"a": 1200.0, "b": 900.0, "c": 1200.0}
