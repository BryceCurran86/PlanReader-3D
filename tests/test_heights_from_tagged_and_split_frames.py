"""Opening heights from elevations: tags, storeys that cannot be shown to stack, split panes, size codes; and courtyards parted at the glass."""
import fitz
from shapely.geometry import Polygon

from pb_residential_opening_heights import (
    drawn_frames, heights_by_tag, heights_printed_beside, heights_storey_by_storey)
from pb_residential_room_cells import outdoors_parted_at_the_glass

MM = 35.2778


def _rect(x, y, w, h):
    return (x, y, x + w / MM, y + h / MM)


def _lines(*segs):
    return [{"type": "s", "items": [("l", fitz.Point(a), fitz.Point(b)) for a, b in segs]}]


def _box_lines(x0, y0, x1, y1):
    return [((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))]


def test_a_side_cut_up_by_cladding_is_still_one_side():
    segs = [((100, 100), (150, 100)), ((100, 140), (150, 140)), ((150, 100), (150, 140)), ((100, 100), (100, 112)), ((100, 112), (100, 127)), ((100, 127), (100, 140))]
    assert drawn_frames(_lines(*segs), MM) == [(100, 100, 150, 140)]


def test_panes_side_by_side_and_one_over_another_make_the_whole_window():
    frames = drawn_frames(_lines(*_box_lines(100, 100, 120, 130), *_box_lines(121, 100, 141, 130), *_box_lines(200, 100, 220, 130), *_box_lines(200, 131, 220, 145)), MM)
    assert (100, 100, 141, 130) in frames and (200, 100, 220, 145) in frames


def test_a_sill_strip_is_not_part_of_the_height():
    assert drawn_frames(_lines(*_box_lines(100, 100, 150, 140), *_box_lines(100, 140, 150, 143)), MM) == [(100, 100, 150, 140)]


def test_the_schedule_reader_does_not_join_windows():
    assert len(drawn_frames(_lines(*_box_lines(100, 100, 150, 140), *_box_lines(160, 100, 210, 140)), 1.0, min_mm=18, max_w_mm=400, max_h_mm=400, in_pieces=False)) == 2


RING = Polygon([(0, 0), (600, 0), (600, 300), (0, 300)])


def _storey(page, places):
    return {"page_index": page, "mm_per_pt": MM, "ring": RING, "openings": [
        {"opening_id": f"o{i}", "bounds_pdf_pts": (x, 296, x + w / MM, 300)} for i, (x, w) in enumerate(places)]}


def test_each_storey_finds_its_own_row_without_the_storeys_being_stacked():
    low = [(50, 900), (200, 1500), (420, 2100)]
    high = [(90, 600), (260, 1800), (500, 1200)]
    frames = [_rect(x + 30, 400, w, 1800) for x, w in low] + [_rect(x + 30, 300, w, 1200) for x, w in high]
    got = heights_storey_by_storey([_storey(0, low), _storey(1, high)], [{"page_index": 9, "frames": frames, "tokens": ()}])
    assert {round(got[(0, f"o{i}")]["height_mm"]) for i in range(3)} == {1800}
    assert {round(got[(1, f"o{i}")]["height_mm"]) for i in range(3)} == {1200}


def test_two_rows_that_fit_equally_give_nothing():
    low = [(50, 900), (200, 1500), (420, 2100)]
    frames = [_rect(x + 30, y, w, h) for x, w in low for y, h in ((400, 1800), (300, 1200))]
    assert heights_storey_by_storey([_storey(0, low)], [{"page_index": 9, "frames": frames, "tokens": ()}]) == {}


def test_a_frame_inside_its_trim_all_along_the_wall():
    ops = [(50, 1500), (200, 1500), (420, 1500)]
    frames = [_rect(x + 30 + 36 / MM, 400, w - 72, 1130) for x, w in ops]
    got = heights_storey_by_storey([_storey(0, ops)], [{"page_index": 9, "frames": frames, "tokens": ()}])
    assert [round(r["height_mm"]) for r in got.values()] == [1202] * 3          # as much trim over and under as at the sides


def test_a_tag_on_the_plan_and_the_elevation():
    st = dict(_storey(0, [(100, 1800)]), tokens=[("W03", (110, 280, 125, 290))])
    sheet = {"page_index": 5, "frames": [_rect(300, 200, 1800, 900), _rect(400, 200, 1800, 1500)], "tokens": [("W3", (310, 205, 320, 212))]}
    got = heights_by_tag([st], [sheet])
    assert round(got[(0, "o0")]["height_mm"]) == 900 and got[(0, "o0")]["elevation_tag"] == "W3"


def test_another_home_s_elevation_is_not_used_and_two_heights_settle_nothing():
    st = dict(_storey(0, [(100, 1800)]), tokens=[("W03", (110, 280, 125, 290))], home={"UNIT 1"})
    one = {"page_index": 5, "home": {"UNIT 1"}, "frames": [_rect(300, 200, 1800, 900)], "tokens": [("W03", (310, 205, 320, 212))]}
    two = {"page_index": 6, "home": {"UNIT 2"}, "frames": [_rect(300, 200, 1800, 1500)], "tokens": [("W03", (310, 205, 320, 212))]}
    assert round(heights_by_tag([st], [one, two])[(0, "o0")]["height_mm"]) == 900
    assert heights_by_tag([dict(st, home=set())], [one, two]) == {}


def test_size_codes_beside_windows_on_the_plan():
    ops = [{"opening_id": f"w{i}", "opening_category": "window", "width_mm": w + 10.0, "bounds_pdf_pts": (x, 100, x + w / MM, 104)}
           for i, (x, w) in enumerate(((50, 1800), (200, 600), (320, 2100)))]
    words = [(x, 110, x + 20, 116, t) for x, t in ((60, "AF0918"), (205, "18-06AW"), (330, "SF1221"))]
    got = heights_printed_beside(ops, words, page_index=0)
    assert [got[f"w{i}"]["height_mm"] for i in range(3)] == [900.0, 1800.0, 1200.0]


def test_a_courtyard_is_parted_from_the_rooms_at_its_sliding_doors():
    space = {"region_id": "r1", "role": "named_region", "labels": ["LIVING", "CENTRAL COURTYARD"], "display_name": "LIVING / CENTRAL COURTYARD", "area_m2": 1.0,
             "polygon_pdf_pts": [[0, 0], [300, 0], [300, 200], [0, 200]]}
    doors = [{"opening_category": "sliding_door", "bounds_pdf_pts": (0, 100, 120, 105)}, {"opening_category": "sliding_door", "bounds_pdf_pts": (180, 100, 300, 105)}]
    names = [("LIVING", 100, 50), ("CENTRAL COURTYARD", 100, 150)]
    got = outdoors_parted_at_the_glass([space], doors, names, mm_per_pt=MM)
    assert [r["labels"] for r in got] == [["LIVING"], ["CENTRAL COURTYARD"]] or [r["labels"] for r in got] == [["CENTRAL COURTYARD"], ["LIVING"]]
    both_rooms = dict(space, labels=["LIVING", "DINING"])
    assert outdoors_parted_at_the_glass([both_rooms], doors, names, mm_per_pt=MM) == [both_rooms]


def test_a_tagged_sliding_door_may_run_hard_against_a_cross_wall():
    from pb_residential_wall_gap_openings import _SLIDER_TAG_RE, tagged_windows_in_drawn_walls

    def wall(p0, p1, weight=0.24):
        return {"type": "s", "color": (0, 0, 0), "width": weight, "items": [("l", fitz.Point(p0), fitz.Point(p1))]}

    frame = [wall((100, 186), (197, 186)), wall((100, 190), (197, 190)), wall((100, 186), (100, 190)), wall((197, 186), (197, 190)),
             wall((102, 188.5), (149, 188.5)), wall((102, 187.4), (149, 187.4)), wall((151, 189.5), (195, 189.5)), wall((151, 188.5), (195, 188.5))]
    beyond = [wall((197, 186), (260, 186)), wall((197, 190), (260, 190))]
    cross = [wall((99, 186), (99, 290), 0.8), wall((96, 186), (96, 290), 0.8)]
    tag = [(140, 193, 152, 200, "SD1")]

    def read(drawn):
        return tagged_windows_in_drawn_walls(drawn, mm_per_pt=MM, words=tag, tag_re=_SLIDER_TAG_RE, category="sliding_door")

    got = read(frame + beyond + cross)
    assert len(got) == 1 and got[0]["opening_category"] == "sliding_door" and abs(got[0]["gap_width_mm"] - 97 * MM) < 60
    assert read(frame + beyond) == []          # nothing to stop it at that end: no wall, no door


def _read(**heights):
    return {(0, k): {"height_mm": h, "height_page_index": 9, "height_frame_pdf_pts": list(f), "wall_side": side} for k, (h, f, side) in heights.items()}


def test_a_wall_read_on_its_own_fills_only_what_the_whole_building_match_left():
    from pb_residential_opening_heights import add_walls_read_alone
    read = {(0, "a"): {"height_mm": 1200.0, "height_page_index": 9, "height_frame_pdf_pts": [0, 0, 10, 10]}}
    add_walls_read_alone(read, _read(a=(1210.0, (0, 0, 10, 10), "top"), b=(1500.0, (20, 0, 30, 10), "top")))
    assert read[(0, "a")]["height_mm"] == 1200.0 and read[(0, "b")] == {"height_mm": 1500.0, "height_page_index": 9, "height_frame_pdf_pts": [20, 0, 30, 10]}


def test_a_wall_that_disagrees_or_takes_anothers_frame_is_left_out_whole():
    from pb_residential_opening_heights import add_walls_read_alone
    was = {(0, "a"): {"height_mm": 1200.0, "height_page_index": 9, "height_frame_pdf_pts": [0, 0, 10, 10]}}
    for alone in (_read(a=(2100.0, (5, 0, 15, 10), "top"), b=(1500.0, (20, 0, 30, 10), "top")),
                  _read(b=(1500.0, (0, 0, 10, 10), "left"), c=(1500.0, (20, 0, 30, 10), "left"))):
        read = dict(was)
        add_walls_read_alone(read, alone)
        assert read == was


def _glazed(st):
    for o in st["openings"]:
        o["opening_category"] = "window"
    return st


def test_a_wall_drawn_part_with_trim_and_part_without_gives_window_heights_on_a_line_drawing_only():
    ops = [(50, 1500), (200, 1500), (420, 1500)]
    frames = [_rect(x + 30 + less / 2 / MM, 400, w - less, 1130) for (x, w), less in zip(ops, (0, 60, 90))]
    sheet = {"page_index": 9, "frames": frames, "tokens": ()}
    got = heights_storey_by_storey([_glazed(_storey(0, ops))], [sheet])
    assert [round(got[(0, f"o{i}")]["height_mm"]) for i in range(3)] == [1130, 1190, 1220]
    assert heights_storey_by_storey([_glazed(_storey(0, ops))], [dict(sheet, shaded=True)]) == {}
    assert heights_storey_by_storey([_storey(0, ops)], [sheet]) == {}                       # doors keep to the plain match


def test_a_low_pane_under_a_window_is_part_of_its_height():
    from pb_residential_opening_heights import drawn_panes
    ops = [(50, 900), (200, 1500), (420, 2100)]
    frames = [_rect(x + 30, 400, w, 1000) for x, w in ops]
    x0, _y0, x1, y1 = frames[0]
    # its bottom is only the slab line, drawn right along the wall
    lines = _lines(((x0, y1 + 1), (x1, y1 + 1)), ((x0, y1 + 1), (x0, y1 + 10)), ((x1, y1 + 1), (x1, y1 + 10)), ((0, y1 + 10), (900, y1 + 10)))
    panes = drawn_panes(lines, MM)
    assert len(panes) == 1
    sheet = {"page_index": 9, "frames": frames, "tokens": (), "panes": panes}
    got = heights_storey_by_storey([_glazed(_storey(0, ops))], [sheet])
    assert abs(got[(0, "o0")]["height_mm"] - (1000 + 10 * MM)) < 5 and round(got[(0, "o1")]["height_mm"]) == 1000
    # a strip of trim, a panel touching the frame, a panel taller than the window, and a door are left as they are
    for pane, st in (((x0, y1 + 1, x1, y1 + 7), _glazed(_storey(0, ops))), ((x0, y1, x1, y1 + 10), _glazed(_storey(0, ops))), ((x0, y1 + 1, x1, y1 + 50), _glazed(_storey(0, ops))), (panes[0], _storey(0, ops))):
        got = heights_storey_by_storey([st], [dict(sheet, panes=[pane])])
        assert round(got[(0, "o0")]["height_mm"]) == 1000


def test_one_elevation_put_on_two_sheets_is_read_but_two_different_ones_are_not():
    ops = [(50, 900), (200, 1500), (420, 2100)]
    sheet = lambda page, h: {"page_index": page, "frames": [_rect(x + 30, 400, w, h) for x, w in ops], "tokens": ()}
    same = heights_storey_by_storey([_storey(0, ops)], [sheet(8, 1800), sheet(9, 1800)])
    assert [round(r["height_mm"]) for r in same.values()] == [1800] * 3
    assert heights_storey_by_storey([_storey(0, ops)], [sheet(8, 1800), sheet(9, 1200)]) == {}


def test_a_size_printed_with_a_spaced_dash_gives_the_height():
    from pb_residential_opening_heights import heights_printed_beside

    words, openings = [], []
    for i, (high, wide) in enumerate([("1,800", 900), ("600", 2100), ("2,100", 600)]):
        x = 100.0 + 200.0 * i
        printed = f"{wide:,}"
        words += [(x, 50.0, x + 14.0, 56.0, high), (x + 15.5, 50.0, x + 17.0, 56.0, "-"), (x + 18.5, 50.0, x + 32.0, 56.0, printed)]
        openings.append({"opening_id": f"w{i}", "opening_category": "window", "width_mm": wide, "bounds_pdf_pts": [x, 64.0, x + wide / 35.3, 67.0]})
    got = heights_printed_beside(openings, words, page_index=0)
    assert {k: v["height_mm"] for k, v in got.items()} == {"w0": 1800.0, "w1": 600.0, "w2": 2100.0}


def test_a_dotted_size_gives_the_height_also_when_it_runs_onto_a_second_line():
    from pb_residential_opening_heights import heights_printed_beside

    words, openings = [], []
    for i, (printed, wide) in enumerate([("1,200.910.XO.DG", 910), ("600.1,200.XO", 1200), ("1,800.910.", 910)]):
        x = 100.0 + 200.0 * i
        words.append((x, 50.0, x + 40.0, 56.0, printed, i, 0, 0))
        openings.append({"opening_id": f"w{i}", "opening_category": "window", "width_mm": wide, "bounds_pdf_pts": [x, 64.0, x + wide / 35.3, 67.0]})
    # a cavity slider sized over two lines, with a front door's size a little further off
    words += [(700.0, 52.0, 715.0, 57.0, "2,340", 8, 0, 0), (700.0, 58.0, 715.0, 63.0, ".870.", 8, 1, 0), (700.0, 88.0, 740.0, 94.0, "2,040.870.", 9, 0, 0)]
    openings.append({"opening_id": "d", "opening_category": "cavity_slider", "width_mm": 870.0, "bounds_pdf_pts": [700.0, 64.0, 724.6, 67.0]})
    got = heights_printed_beside(openings, words, page_index=0)
    assert {k: v["height_mm"] for k, v in got.items()} == {"w0": 1200.0, "w1": 600.0, "w2": 1800.0, "d": 2340.0}
    # a level is not a size
    assert not heights_printed_beside(openings, [(*w[:4], "36.510", *w[5:]) for w in words], page_index=0)
