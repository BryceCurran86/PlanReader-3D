"""Rules learned from public plan sets: plans titled under the drawing, levels that give heights, boxes on a floor, unread sheets."""
from types import SimpleNamespace

import fitz

from pb_geometry_approved_interior import structural_plan_with_legend_only
from pb_residential_heights_ceilings import height_for_storey, read_named_level_heights
from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import room_names_without_a_room, without_rooms_inside_rooms
from pb_residential_takeoff_schedule import build_takeoff_schedule, building_totals
from pb_source_floor_plan_page_scope import (
    FLOOR_PLAN, NOT_FLOOR_PLAN_PAGE_EXISTING_BUILDING, classify_source_floor_plan_pages, drawn_floor_plan_title)

SQ = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def sheet(doc, *texts, lines=250):
    page = doc.new_page(width=1190, height=842)
    for k in range(lines):
        page.draw_line((100 + k, 100), (100 + k, 400))
    for k, (text, size) in enumerate(texts):
        page.insert_text((60, 500 + 30 * k), text, fontsize=size)
    return page


def picked(doc):
    return [d.page_index for d in classify_source_floor_plan_pages(doc, range(len(doc)), allow_drawn_titles=True).decisions
            if d.classification == FLOOR_PLAN]


def test_a_plan_titled_under_its_drawing_is_a_floor_plan():
    doc = fitz.open()
    assert drawn_floor_plan_title(sheet(doc, ("UNIT 1 - FLOOR PLAN 1:100", 14)))
    assert drawn_floor_plan_title(sheet(doc, ("Floor Plan - Upper", 12)))
    assert picked(doc) == [0, 1]
    assert [d for d in classify_source_floor_plan_pages(doc, range(2)).decisions if d.classification == FLOOR_PLAN] == []


def test_a_note_a_drawing_list_and_another_drawing_are_not():
    doc = fitz.open()
    assert drawn_floor_plan_title(sheet(doc, ("REFER TO FLOOR PLAN FOR SETOUT", 14))) is None
    assert drawn_floor_plan_title(sheet(doc, ("FLOOR PLAN", 10), ("SITE PLAN", 10), ("ROOF PLAN", 10), ("ELEVATIONS", 10))) is None
    assert drawn_floor_plan_title(sheet(doc, ("SITE PLAN", 18), ("FLOOR PLAN", 10))) is None
    assert drawn_floor_plan_title(sheet(doc, ("FLOOR PLAN", 14), lines=5)) is None


def test_the_key_of_elevation_marks_does_not_outrank_the_sheet_title():
    assert drawn_floor_plan_title(sheet(fitz.open(), ("Floor Plan - Lower", 8), ("Elevations", 11))) == "Floor Plan - Lower"


def test_the_building_as_it_stands_is_left_out_only_beside_a_proposed_plan():
    doc = fitz.open()
    sheet(doc, ("EXISTING FLOOR PLAN", 14))
    assert picked(doc) == [0]
    sheet(doc, ("PROPOSED FLOOR PLAN", 14))
    assert picked(doc) == [1]
    assert classify_source_floor_plan_pages(doc, range(2), allow_drawn_titles=True).decisions[0].reason_code == NOT_FLOOR_PLAN_PAGE_EXISTING_BUILDING


def test_a_schedule_or_notes_beside_the_plan_do_not_make_two_drawings():
    d = lambda *views: SimpleNamespace(classification=FLOOR_PLAN, is_mixed_sheet=True, view_types=views, viewport_types=(), title="GROUND FLOOR PLAN",
                                       authenticated_floor_plan_viewport_count=1)
    assert structural_plan_with_legend_only(d(FLOOR_PLAN, "schedule", "legend"))
    assert not structural_plan_with_legend_only(d(FLOOR_PLAN, "elevation"))


def levels(*rows):
    page = fitz.open().new_page(width=1190, height=842)
    for x, y, text in rows:
        page.insert_text((x, y), text, fontsize=8)
    return read_named_level_heights(page)


def test_two_printed_levels_give_the_height_when_the_drawing_agrees():
    gap = 2400 / 100 / 25.4 * 72            # 2.4 m at 1:100
    assert [h["value_mm"] for h in levels((100, 300, "CEILING RL 45.600"), (100, 300 + gap, "GROUND FLOOR FFL 43.200"))] == [2400]
    assert levels((100, 300, "CEILING RL 45.600"), (100, 300 + 1.15 * gap, "GROUND FLOOR FFL 43.200")) == []      # another drawing's level
    assert levels((100, 300, "RAKED CEILING RL 45.600"), (100, 300 + gap, "GROUND FLOOR FFL 43.200")) == []


def test_two_bare_level_names_take_the_size_drawn_between_them():
    page = fitz.open().new_page(width=1190, height=842)
    page.insert_text((100, 300), "CEILING", fontsize=8)
    page.insert_text((100, 374), "FLOOR LEVEL", fontsize=8)
    assert read_named_level_heights(page) == []
    page.insert_text((170, 347), "2,550", fontsize=8, rotate=90)
    assert [h["value_mm"] for h in read_named_level_heights(page)] == [2550]


def test_levels_named_for_each_dwelling_and_storey_with_their_level_underneath():
    gap = 2980 / 100 / 25.4 * 72
    page = fitz.open().new_page(width=1190, height=842)
    for y, name, level in ((300, "D1 - LFCL", "33.71"), (300 + gap, "D1 - LFFL", "30.73")):
        page.insert_text((100, y), name, fontsize=7)
        page.insert_text((112, y + 8), level, fontsize=7)
    assert [(h["value_mm"], h["storey"]) for h in read_named_level_heights(page)] == [(2980, "L")]


def test_the_floor_level_printed_on_a_plan_picks_its_own_storeys_height():
    spans = [{"value_mm": 2980, "kind": "ceiling", "storey": "L", "level": "30730.0"}, {"value_mm": 2700, "kind": "ceiling", "storey": "L", "level": "30500.0"},
             {"value_mm": 2400, "kind": "ceiling", "storey": "U", "level": "33500.0"}]
    assert height_for_storey(spans, "UNIT 1 FLOOR PLAN FFL AHD: 30.725")[0] == 2980
    assert height_for_storey(spans, "UNIT 2 FLOOR PLAN FFL AHD: 30.500")[0] == 2700
    assert height_for_storey(spans, "UNIT 2 FLOOR PLAN")[0] is None                # nothing says which storey


ROOM = {"region_id": "a", "labels": ["LIVING"], "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": SQ(0, 0, 100, 100)}
TABLE = {"region_id": "b", "labels": ["DINING"], "display_name": "DINING", "role": "named_region", "polygon_pdf_pts": SQ(20, 20, 50, 40)}


def test_a_table_drawn_on_a_floor_is_not_a_second_room():
    rows = without_rooms_inside_rooms([ROOM, TABLE])
    assert [(r["region_id"], r["labels"]) for r in rows] == [("a", ["LIVING", "DINING"])]
    assert len(without_rooms_inside_rooms([ROOM, TABLE], keep={"b"})) == 2      # a zone with a printed size
    beside = dict(TABLE, polygon_pdf_pts=SQ(90, 20, 130, 60))
    assert len(without_rooms_inside_rooms([ROOM, beside])) == 2


def test_a_room_name_in_no_room_holds_the_totals():
    find = lambda names, **kw: room_names_without_a_room([ROOM], names, _OUTLINED_ROOM_RE, mm_per_pt=35.0, **kw)
    assert find([("LIVING", 50, 50), ("BED 1", 150, 50), ("LIVING", 110, 50)]) == ["BED 1"]
    assert find([("BED 2", 900, 50), ("3,000 BED 2", 150, 50), ("DECK OVER", 150, 50)]) == []      # a table, a size string, a note
    assert find([("VOID", 150, 50), ("LIFT", 150, 60)]) == []                                   # no floor to leave out
    faded = [(140, 40, 170, 60)]                                                                 # the house as it stands, printed in grey
    assert find([("EX. BED", 150, 50), ("LIVING", 50, 50)], faded=faded) == []
    assert find([("EX. BED", 150, 50)], faded=faded) == ["EX. BED"]                             # every name grey: none is faded
    closed = {"status": "CANDIDATE", "outer_ring_pdf_pts": SQ(-3, -3, 103, 103)}
    assert find([("BED 1", 150, 20), ("BED 2", 150, 80)], outer_wall=closed) == []               # in line along a dimension line
    assert find([("BED 1", 400, 50)], outer_wall=closed) == []                                   # nowhere near the house
    assert find([("BED 1", 150, 50)], outer_wall=closed) == ["BED 1"]                            # alone by the wall: a room built on
    takeoff = {"measurements": {"mm_per_pt": 35.0, "floor_measurements": [{"region_id": "a", "finished_installation_area_m2": 12.0}]}}
    floor = lambda **kw: next(r for r in build_takeoff_schedule(takeoff, regions=[ROOM], **kw)["rows"] if r["key"] == "floor")
    assert floor()["status"] == "Measured"
    held = floor(unread_rooms=["BED 1"])
    assert held["status"] == "Needs review" and "BED 1" in held["note"]
    rows = {r["key"]: r for r in build_takeoff_schedule(takeoff, regions=[ROOM], unread_rooms=["PATIO"])["rows"]}
    assert rows["floor"]["status"] == "Measured" and rows["outdoor_unread"]["quantity"] is None and "PATIO" in rows["outdoor_unread"]["item"]


def test_a_floor_plan_that_gave_nothing_keeps_the_building_total_open():
    takeoff = {"measurements": {"mm_per_pt": 35.0, "floor_measurements": [{"region_id": "a", "finished_installation_area_m2": 12.0}]}}
    s = build_takeoff_schedule(takeoff, regions=[ROOM])
    assert building_totals([s])[0]["Status"] == "Measured"
    held = building_totals([s], [4])[0]
    assert held["Status"] == "Needs review" and "PDF page 5" in held["Notes"]


def test_a_void_is_no_floor_and_a_room_with_a_void_noted_in_it_still_is():
    from pb_residential_materials_measurements import compute_independent_residential_measurements
    regions = [dict(ROOM, labels=[n], display_name=n, region_id=n, polygon_pdf_pts=SQ(x, 0, x + 100, 100))
               for n, x in (("VOID", 0), ("GARAGE / VOID OVER", 110), ("BED 1", 220))]
    m = compute_independent_residential_measurements(regions, [], mm_per_pt=35.0, wall_height_mm=None)
    rows = {r["region_id"]: r for r in build_takeoff_schedule({"measurements": m}, regions=regions)["rows"] for r in [dict(r, region_id=r["key"])]}
    assert rows["floor"]["quantity"] < 2.2 * 12.25 and round(rows["void"]["quantity"], 2) == 12.25
    ceilings = {c["region_id"]: c["measured_ceiling_area_m2"] for c in m["ceiling_measurements"]}
    assert ceilings["VOID"] == 0 and ceilings["GARAGE / VOID OVER"] > 11


def test_a_second_storey_on_the_sheet_has_its_own_outer_wall():
    from pb_residential_wall_envelope import outline_shape, trace_exterior_wall_envelope
    wall = lambda x0, y0, x1, y1: {"items": [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(SQ(x0, y0, x1, y1), SQ(x0, y0, x1, y1)[1:] + SQ(x0, y0, x1, y1)[:1])],
                                   "width": 1.0, "color": (0, 0, 0), "type": "s", "rect": fitz.Rect(x0, y0, x1, y1), "seqno": 0}
    drawings = [wall(0, 0, 200, 200), wall(5, 5, 195, 195), wall(400, 0, 550, 200), wall(405, 5, 545, 195)]
    regions = [dict(ROOM, polygon_pdf_pts=SQ(5, 5, 195, 195)), dict(ROOM, region_id="b", polygon_pdf_pts=SQ(405, 5, 545, 195))]
    e = trace_exterior_wall_envelope(drawings, mm_per_pt=35.0, regions=regions, without_attachments=True)
    assert e["status"] == "CANDIDATE" and len(e["other_outer_rings_pdf_pts"]) == 1
    assert abs(e["perimeter_m"] - (800 + 700) * 0.035) < 0.1 and outline_shape(e).area > 69000


def test_the_outer_wall_at_another_line_weight_needs_the_printed_sizes_both_ways():
    from pb_residential_wall_envelope import cross_check_scale_against_printed_overalls
    ring = {"status": "CANDIDATE", "outer_ring_pdf_pts": SQ(100, 100, 400, 300)}                    # 10,500 x 7,000 at 35 mm a point
    word = lambda cx, cy, t, up=False: (cx - 8, cy - 3, cx + 8, cy + 3, t) if not up else (cx - 3, cy - 8, cx + 3, cy + 8, t)
    chain = [word(150, 80, "3500"), word(300, 80, "7000")]
    side = [word(80, 200, "7,000", True)]
    assert cross_check_scale_against_printed_overalls(ring, chain + side, mm_per_pt=35.0)["status"] == "VERIFIED"
    moved = [word(250, 80, "3500"), word(390, 80, "7000")]                                          # the same sizes over other parts
    assert cross_check_scale_against_printed_overalls(ring, moved + side, mm_per_pt=35.0)["status"] == "PARTIAL"


def test_the_ceiling_height_printed_in_the_rooms_is_used_when_they_all_agree():
    from pb_residential_heights_ceilings import ceiling_height_printed_on_the_plan
    page = fitz.open().new_page()
    page.insert_text((60, 60), "LIVING CH: 2,400 mm")
    page.insert_text((60, 90), "BED 1 CH - 2400")
    page.insert_text((60, 120), "RAKED CEILING")
    assert ceiling_height_printed_on_the_plan(page) == 2400
    page.insert_text((60, 150), "ENTRY [CL 2700]")
    assert ceiling_height_printed_on_the_plan(page) is None


def test_a_typed_wall_height_applies_only_while_entered_and_is_named_on_the_row():
    from pb_residential_heights_ceilings import entered_wall_height, wall_heights_entered
    with wall_heights_entered({3: 2550, 4: 10}):
        assert entered_wall_height(3) == 2550 and entered_wall_height(4) is None
    assert entered_wall_height(3) is None
    takeoff = {"measurements": {"mm_per_pt": 35.0, "wall_measurements": {"total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 10.0,
                                                                        "total_net_wall_area_m2": 70.0}}}
    row = next(r for r in build_takeoff_schedule(takeoff, entered_wall_height_mm=2550.0)["rows"] if r["key"] == "inner_wall")
    assert "you entered, 2,550 mm" in row["note"]


def test_filled_walls_that_close_give_the_outer_wall_and_a_missing_wall_holds_it():
    from shapely.geometry import box
    from pb_residential_wall_envelope import envelope_of_solid_walls
    # 1 pt = 50 mm: a 10 m x 8 m house, 250 mm filled walls, one window filling a gap
    walls = [box(0, 0, 200, 5), box(0, 155, 200, 160), box(0, 0, 5, 160), box(195, 0, 200, 60), box(195, 100, 200, 160)]
    window = [{"bounds_pdf_pts": [195, 60, 200, 100]}]
    rooms = [{"role": "named_region", "display_name": "LIVING", "polygon_pdf_pts": [[5, 5], [195, 5], [195, 155], [5, 155]]}]
    held = {"status": "ABSTAINED", "reason": "wall_faces_do_not_close"}
    got = envelope_of_solid_walls(held, walls, window, rooms, mm_per_pt=50.0)
    assert got["status"] == "CANDIDATE" and abs(got["perimeter_m"] - 36.0) < 0.05 and abs(got["footprint_area_m2"] - 80.0) < 0.1
    assert envelope_of_solid_walls(held, walls, [], rooms, mm_per_pt=50.0)["status"] == "ABSTAINED"
    # a window nobody read: its glass is drawn along the wall across the break, so the wall line carries on over it
    glass = [{"items": [("l", (197.5, 60.0), (197.5, 100.0))]}]
    got = envelope_of_solid_walls(held, walls, [], rooms, mm_per_pt=50.0, drawings=glass)
    assert got["status"] == "CANDIDATE" and abs(got["perimeter_m"] - 36.0) < 0.05
    # a line across the break only, or a break wider than a window, stays open
    assert envelope_of_solid_walls(held, walls, [], rooms, mm_per_pt=50.0, drawings=[{"items": [("l", (190, 80), (205, 80))]}])["status"] == "ABSTAINED"
    wide = [box(0, 0, 200, 5), box(0, 155, 200, 160), box(0, 0, 5, 160), box(195, 0, 200, 40), box(195, 100, 200, 160)]
    assert envelope_of_solid_walls(held, wide, [], rooms, mm_per_pt=50.0, drawings=[{"items": [("l", (197.5, 40.0), (197.5, 100.0))]}])["status"] == "ABSTAINED"


def test_an_outer_wall_that_does_not_close_is_offered_round_the_rooms_for_review():
    from shapely.geometry import box
    from pb_residential_materials_measurements import outside_wall_round_the_rooms
    got = outside_wall_round_the_rooms([box(0, 0, 98, 100), box(102, 0, 200, 100)], [({"opening_area_m2": 2.0}, box(40, -3, 60, 0)),
                                                                                     ({"opening_area_m2": 1.6}, box(98, 40, 102, 56))], 0.05, 2.5)
    assert got["review_outside_wall_run_m"] == 30.0 and got["review_outside_wall_net_area_m2"] == 73.0
    takeoff = {"measurements": {"mm_per_pt": 50.0, "wall_measurements": {"exterior_perimeter_basis": "outer_wall_line_not_traced", **got}}}
    row = next(r for r in build_takeoff_schedule(takeoff)["rows"] if r["key"] == "outer_wall")
    assert row["quantity"] == 73.0 and row["status"] == "Needs review" and "did not close" in row["note"]


def test_a_plan_titled_by_its_storey_alone_needs_its_scale_under_it():
    from pb_source_floor_plan_page_scope import _leading_floor_plan_title
    title, scale = (12.0, "GROUND FLOOR", (60, 370, 160, 384)), (7.0, "1 : 100", (60, 388, 90, 396))
    beside = (12.0, "REFLECTED CEILING PLAN", (340, 370, 500, 384))
    assert _leading_floor_plan_title([title, scale, beside]) == "GROUND FLOOR"
    assert _leading_floor_plan_title([title, beside]) is None
    assert _leading_floor_plan_title([(9.0, "Upstairs Floor Plan", (0, 0, 90, 9))]) == "Upstairs Floor Plan"


def test_the_floor_area_printed_on_the_plan_confirms_or_holds_the_traced_floor():
    from pb_residential_takeoff_schedule import printed_floor_area
    assert printed_floor_area("24 March 03 Floor Area = 128.00m\u00b2 All windows") == 128.0
    assert printed_floor_area("Lower FLOOR AREA 121.28m2 Upper FLOOR AREA 191.34m2") is None
    assert printed_floor_area("TOTAL FLOOR AREA 312.62m2") is None
    takeoff = {"measurements": {"mm_per_pt": 35.0, "floor_measurements": [
        {"region_id": "a", "display_name": "LIVING", "floor_polygon_area_m2": 120.0, "finished_installation_area_m2": 120.0}]}}
    def floor(outline, printed):
        wall = {"status": "CANDIDATE", "footprint_area_m2": outline, "outer_ring_pdf_pts": []}
        return next(r for r in build_takeoff_schedule(takeoff, outer_wall=wall, printed_floor_area_m2=printed)["rows"] if r["key"] == "floor")
    assert floor(142.17, 128.0)["status"] == "Needs review" and floor(128.1, 128.0)["status"] == "Measured"
    assert floor(142.17, 600.0)["status"] == "Measured"


def test_a_room_name_on_a_dimension_line_outside_a_proved_outer_wall_is_not_a_room():
    from pb_residential_room_cells import rooms_inside_or_outdoor
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [200, 0], [200, 160], [0, 160], [0, 0]]}
    def room(name, x):
        return {"display_name": name, "polygon_pdf_pts": [[x, 10], [x + 40, 10], [x + 40, 50], [x, 50]]}
    assert [r["display_name"] for r in rooms_inside_or_outdoor([room("BATH", 20), room("HALL", 220), room("DECK", 220)], wall)] == ["BATH", "DECK"]


def _dimension_line(x0, x1, y):
    """A dimension line between two ticks, with the witness lines at its ends."""
    P = fitz.Point
    return [{"type": "s", "width": 0.2, "color": (0, 0, 0), "items": [("l", P(*a), P(*b))]}
            for a, b in (((x0, y), (x1, y)), ((x0, y - 4), (x0, y + 4)), ((x1, y - 4), (x1, y + 4)))]


def test_the_scale_is_the_one_the_printed_sizes_come_out_right_at():
    from pb_residential_scale_chains import areas_confirm_scale, dimensions_confirm, scale_from_room_sizes
    at_100 = 25.4 / 72.0 * 100
    sizes, drawings, words = (9400, 7600, 4200, 3100, 1800), [], []
    for k, mm in enumerate(sizes):
        y, long = 40.0 + 30 * k, mm / at_100
        drawings += _dimension_line(50.0, 50.0 + long, y)
        words.append((str(mm), (50 + long / 2 - 8, y - 8, 50 + long / 2 + 8, y - 1)))
    assert dimensions_confirm(at_100, words, drawings) and not dimensions_confirm(2 * at_100, words, drawings)
    rooms, named = [], []
    for k, (a, b) in enumerate(((4.1, 4.2), (3.2, 1.9), (2.4, 2.0))):
        x, w, h = 100.0 + 200 * k, a * 1000 / at_100, b * 1000 / at_100
        rooms.append({"region_id": str(k), "polygon_pdf_pts": [(x, 100), (x + w, 100), (x + w, 100 + h), (x, 100 + h)]})
        named.append((x + w / 2 - 12, 100 + h / 2 - 3, x + w / 2 + 12, 100 + h / 2 + 3, f"{a} x {b}"))
    assert abs(scale_from_room_sizes(named, rooms)["mm_per_pt"] / at_100 - 1) < 0.01
    assert areas_confirm_scale(rooms, [{"region_id": str(k), "area_m2": a} for k, a in enumerate((17.2, 6.1, 4.8))], at_100)
    assert not areas_confirm_scale(rooms, [{"region_id": str(k), "area_m2": a} for k, a in enumerate((17.2, 6.1, 4.8))], 2 * at_100)


def test_areas_are_held_when_nothing_on_the_plan_confirms_its_scale():
    takeoff = {"measurements": {"mm_per_pt": 70.0, "floor_measurements": [
        {"region_id": "a", "display_name": "LIVING", "floor_polygon_area_m2": 120.0, "finished_installation_area_m2": 120.0}]}}
    row = next(r for r in build_takeoff_schedule(takeoff, scale_unconfirmed=True)["rows"] if r["key"] == "floor")
    assert row["status"] == "Needs review" and "confirms its scale" in row["note"]


def test_ordinary_doors_confirm_a_scale_and_doors_at_the_wrong_paper_size_do_not():
    from pb_residential_scale_chains import doors_confirm_scale
    def doors(k):
        return [{"detector": "drawn_swing_arc", "measured_leaf_width_mm": w * k} for w in (820, 820, 720, 870, 1200)]
    assert doors_confirm_scale(doors(1.0)) and not doors_confirm_scale(doors(1.414)) and not doors_confirm_scale(doors(0.707))
    assert doors_confirm_scale(doors(1.0)[:3]) and not doors_confirm_scale(doors(1.0)[:2])


def test_one_plan_drawn_for_several_levels_is_counted_once_for_each():
    from pb_residential_takeoff_schedule import building_totals, levels_on_one_plan
    assert levels_on_one_plan(["LEVEL 1, 2 & 3 PLAN", "Notes"]) == (1, 2, 3)
    assert levels_on_one_plan(["Level 5-6 (Typical) GA Plan"]) == (5, 6)
    assert levels_on_one_plan(["LEVEL 4 PLAN"]) == () and levels_on_one_plan(["LEVEL 1-2 PLAN", "LEVEL 3-4 PLAN"]) == ()
    row = {"key": "floor", "quantity": 100.0, "status": "Measured", "note": ""}
    total = building_totals([{"rows": [row]}, {"rows": [row], "levels_on_this_plan": [1, 2, 3]}])[0]
    assert total["Total (m\u00b2)"] == 400.0 and "counted 3 times" in total["Notes"]


def test_no_old_company_name_hides_in_the_app_source():
    import base64, re, zlib
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for path in (root / "pb_takeoff_v11.py", root / "pb_takeoff_v11_base.py", root / "pb_planreader_3d_app.py"):
        text = path.read_text(encoding="utf-8")
        for packed in re.findall(r'"([A-Za-z0-9+/=]{400,})"', text):
            try:
                text += zlib.decompress(base64.b64decode(packed)).decode("utf-8")
            except Exception:
                continue
        assert "brushworks" not in text.lower(), path.name


def test_an_outer_wall_that_leaves_out_part_of_the_building_is_found():
    from pb_residential_takeoff_schedule import house_outside_the_wall
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [200, 0], [200, 200], [0, 200], [0, 0]]}
    def room(name, x):
        return {"display_name": name, "labels": [name], "role": "room", "polygon_pdf_pts": [[x, 0], [x + 50, 0], [x + 50, 50], [x, 50]]}
    def door(x):
        return {"detector": "drawn_swing_arc", "closed_line_pdf_pts": [[x, 10], [x, 33]]}
    assert house_outside_the_wall(wall, [room("BED 1", 20), room("PORCH", 220)], [door(60), door(200)], 35.278) == []
    assert house_outside_the_wall(wall, [room("LAUNDRY", 220)], [door(300), door(330)], 35.278) == ["LAUNDRY", "2 openings"]
    def roller(x):
        return {"detector": "printed_size", "opening_category": "garage_door", "bounds_pdf_pts": [x, 10, x + 4, 80]}
    assert house_outside_the_wall(wall, [], [roller(260)], 35.278) == []                       # marked on its dimension line, two metres off the wall
    assert house_outside_the_wall(wall, [], [roller(500)], 35.278) == ["1 opening"]            # in the wall of a part that was not traced
    gate = lambda x: {**roller(x), "detector": "swing_between_solid_wall_ends"}
    assert house_outside_the_wall(wall, [], [gate(500)], 35.278) == [] and house_outside_the_wall(wall, [], [gate(500), gate(560)], 35.278) == ["2 openings"]


def test_two_floor_plans_of_one_building_hold_the_roof_and_slab_and_separate_homes_do_not():
    from pb_residential_storey_footprints import may_be_storeys_of_one_building as may

    assert may(["PROPOSED LOWER GROUND FLOOR PLAN", "PROPOSED GROUND FLOOR / SITE PLAN"])
    assert may(["Floor Plan Level 1", "Floor Plan Level 2"])
    assert may(["FLOOR PLAN", "FLOOR PLAN"])     # nothing says which, so it is held
    assert not may(["UNIT 1 - FLOOR PLAN", "UNIT 2 - FLOOR PLAN"])
    assert not may(["Ground Floor Plan (Units 1-4)", "Ground Floor Plan (Units 5-7)"])


def test_a_set_with_nothing_to_measure_says_why(tmp_path):
    import fitz
    from pb_ordered_geometry_review_ui import no_floor_plan_message

    doc = fitz.open()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20)); pix.clear_with(200)
    doc.new_page().insert_image(fitz.Rect(0, 0, 500, 500), pixmap=pix)
    doc.save(tmp_path / "scan.pdf")
    assert "scanned pictures" in no_floor_plan_message(tmp_path / "scan.pdf")
    words = fitz.open(); words.new_page().insert_text((50, 50), "a report of more than ten words that has no floor plan in it")
    words.save(tmp_path / "words.pdf")
    assert "no floor plan was found" in no_floor_plan_message(tmp_path / "words.pdf")


def grey_walls(tone, x=0.0):
    """Nine wall shapes joined into one plan, filled in one grey. Scale 35.278 mm to a point: 200 mm walls."""
    bars = [(0, 0, 200, 6), (0, 0, 6, 150), (0, 144, 200, 150), (194, 0, 200, 150), (60, 6, 66, 60), (60, 85, 66, 144),
            (130, 6, 136, 60), (130, 85, 136, 144), (66, 70, 130, 76)]
    return [{"type": "f", "fill": (tone,) * 3, "color": None, "width": 0, "rect": fitz.Rect(x + a, b, x + c, d), "items": [("re", fitz.Rect(x + a, b, x + c, d), 1)]}
            for a, b, c, d in bars]


def test_mid_grey_walls_are_walls_and_scattered_grey_is_not():
    from pb_residential_ingestion_suite import SOLID_WALL_FILL_MAX_LUM, _solid_wall_tone

    tone = lambda drawings: _solid_wall_tone(drawings, 35.278, 1190, 842)
    assert tone(grey_walls(0.1)) == SOLID_WALL_FILL_MAX_LUM                       # dark walls: nothing lighter is taken
    assert 0.6 < tone(grey_walls(0.6)) < 0.7
    apart = [{**d, "rect": fitz.Rect(*r), "items": [("re", fitz.Rect(*r), 1)]}
             for k, d in enumerate(grey_walls(0.6)) for r in [(100 * k, 80 * k, 100 * k + 90, 80 * k + 6)]]
    assert tone(apart) == SOLID_WALL_FILL_MAX_LUM


def test_room_names_on_a_dimension_line_are_not_rooms():
    from pb_residential_room_cells import names_on_dimension_lines, without_dimension_line_rooms

    words = [(390, 100, 420, 108, "STORE"), (398, 110, 412, 118, "720"), (90, 100, 120, 108, "STORE"), (90, 200, 120, 208, "LINEN"), (98, 210, 112, 218, "870")]
    names = [("STORE", 405.0, 104.0), ("STORE", 105.0, 104.0), ("LINEN", 105.0, 204.0)]
    captions = names_on_dimension_lines(names, words)
    assert captions == [("STORE", 405.0, 104.0)]                                  # the linen cupboard is named once, in its room
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": SQ(50, 50, 300, 300)}
    inside, outside = ({"role": "named_region", "labels": ["STORE"], "polygon_pdf_pts": SQ(x, 80, x + 60, 130)} for x in (80, 380))
    assert without_dimension_line_rooms([inside, outside], captions, names[1:], wall) == [inside]
    assert without_dimension_line_rooms([inside, outside], captions, names[1:], None) == [inside, outside]
    # the room's own name has a size by it too, its door's: where each stands settles which one is the caption
    assert without_dimension_line_rooms([inside, outside], [], names, wall, names) == [inside]


def test_wall_areas_say_when_an_opening_is_still_in_them():
    walls = {"total_net_wall_area_m2": 90.0, "total_gross_wall_area_m2": 100.0, "total_opening_deduction_m2": 10.0, "external_wall_net_area_m2": 45.0,
             "external_wall_gross_area_m2": 50.0, "external_wall_opening_deduction_m2": 5.0, "exterior_perimeter_m": 20.0}
    sized, inner = {"opening_id": "a", "opening_area_m2": 2.0, "wall_location": "external"}, {"opening_id": "b", "wall_location": "internal", "takeoff_width_mm": 820}
    def rows(openings, **kw):
        s = build_takeoff_schedule({"measurements": {"wall_measurements": walls}, "openings": openings}, **kw)
        return {r["key"]: r for r in s["rows"]}
    assert {rows([sized])[k]["status"] for k in ("inner_wall", "outer_wall")} == {"Measured"}
    held = rows([sized, inner])
    assert held["inner_wall"]["status"] == "Needs review" and "0.8 m wide" in held["inner_wall"]["note"] and held["inner_wall"]["quantity"] == 90.0
    assert held["outer_wall"]["status"] == "Measured"
    assert rows([sized], tags_not_read=[{"kind": "window", "tags_printed": 5, "openings_read": 1}])["outer_wall"]["status"] == "Needs review"


def test_typed_opening_heights_apply_only_while_entered_and_are_named_on_the_row():
    from pb_ordered_geometry_review_ui import openings_without_a_height
    from pb_residential_heights_ceilings import entered_opening_heights, opening_height_kind, opening_heights_entered

    with opening_heights_entered({"door": 2040, "window": 10, "chimney": 900}):
        assert dict(entered_opening_heights()) == {"door": 2040.0}
    assert not entered_opening_heights()
    assert [opening_height_kind(c) for c in ("hinged_door", "sliding_window", "garage_door", "open_passage", "cavity_slider")] == \
        ["door", "window", "garage_door", "open_passage", "door"]
    op = {"opening_id": "a", "opening_category": "door", "wall_location": "internal"}
    page = lambda o: {"pages": [{"residential_review": {"unified_nine_trade_takeoff": {"openings": [o]}}}]}
    sized = dict(op, opening_height_mm=2040.0, opening_area_m2=1.7, height_evidence={"height_source": "entered_by_the_estimator"})
    assert openings_without_a_height(page(op)) == {"door": 1} and openings_without_a_height(page(sized)) == {}
    walls = {"total_net_wall_area_m2": 90.0, "total_gross_wall_area_m2": 91.7, "total_opening_deduction_m2": 1.7}
    row = next(r for r in build_takeoff_schedule({"measurements": {"wall_measurements": walls}, "openings": [sized]})["rows"] if r["key"] == "inner_wall")
    assert row["status"] == "Measured" and "doors 2,040 mm" in row["note"]


def test_a_door_the_plans_give_no_height_takes_the_standard_height_for_its_ceiling():
    from pb_residential_heights_ceilings import standard_door_height_mm
    assert standard_door_height_mm(2700) == 2040 and standard_door_height_mm(2999) == 2040
    assert standard_door_height_mm(3000) == 2340 and standard_door_height_mm(3600) == 2340
    assert standard_door_height_mm(None) is None                                    # no ceiling height: no door height either
    door = {"opening_id": "d1", "opening_category": "door", "opening_height_mm": 2040, "opening_area_m2": 1.67,
            "height_evidence": {"height_source": "standard_door_height_for_the_ceiling"}}
    takeoff = {"openings": [door], "measurements": {"mm_per_pt": 35.0, "wall_measurements": {
        "total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 1.67, "total_net_wall_area_m2": 78.33}}}
    row = next(r for r in build_takeoff_schedule(takeoff)["rows"] if r["key"] == "inner_wall")
    assert "standard 2,040 mm" in row["note"]


def test_the_owners_standard_heights_leave_the_lines_measured():
    from pb_ordered_geometry_review_ui import openings_without_a_height

    walls = {
        "total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 1.67, "total_net_wall_area_m2": 78.33,
        "internal_dry_plasterboard_net_m2": 78.33,
        "external_wall_gross_area_m2": 40.0, "external_wall_opening_deduction_m2": 1.67,
        "external_wall_net_area_m2": 38.33, "exterior_perimeter_m": 20.0,
    }
    door = {"opening_id": "d", "opening_category": "door", "wall_location": "internal",
            "opening_height_mm": 2040, "opening_area_m2": 1.67,
            "height_evidence": {"height_source": "standard_door_height_for_the_ceiling"}}
    garage = {"opening_id": "g", "opening_category": "garage_door", "wall_location": "external",
              "opening_height_mm": 2400, "opening_area_m2": 5.0,
              "height_evidence": {"height_source": "standard_garage_door_height"}}
    takeoff = {"openings": [door], "measurements": {"wall_measurements": walls},
               "architraves": {"total_architrave_lm": 10.0},
               "complete_trades": {"roof_details_and_insulation": {"insulation": {"external_wall_batts_area_m2": 38.33}}}}

    def rows(openings):
        return {r["key"]: r for r in build_takeoff_schedule({**takeoff, "openings": openings})["rows"]}

    for row in (rows([door]), rows([garage]), rows([door, garage])):
        assert row["inner_wall"]["status"] == row["outer_wall"]["status"] == row["architrave"]["status"] == "Measured"
    assert "standard 2,040 mm" in rows([door])["inner_wall"]["note"] and "standard 2,400 mm" in rows([garage])["inner_wall"]["note"]
    report = {"pages": [{"residential_review": {"unified_nine_trade_takeoff": {"openings": [door, garage]}}}]}
    assert openings_without_a_height(report) == {}                       # nothing left to ask for


def test_dwellings_shaded_with_their_printed_area_give_their_outline():
    from pb_residential_wall_envelope import envelope_of_printed_units

    def shade(x0, y0, x1, y1, fill=(0.9, 0.95, 0.95)):
        return {"fill": fill, "items": [("l", (x0, y0), (x1, y0)), ("l", (x1, y0), (x1, y1)), ("l", (x1, y1), (x0, y1)), ("l", (x0, y1), (x0, y0))]}

    # 1 pt = 50 mm: two 10 m x 8 m dwellings either side of a 250 mm wall, a third shaded alike, and a bin room with no dwelling tag
    drawings = [shade(0, 0, 200, 160), shade(205, 0, 405, 160), shade(0, 300, 200, 460), shade(300, 300, 400, 400, (1.0, 1.0, 1.0))]
    words = [(90, 70, 110, 80, "80m²"), (90, 90, 110, 100, "U.01"), (295, 70, 315, 80, "80m²"), (295, 90, 315, 100, "U.02"),
             (90, 370, 110, 380, "75m²"), (90, 390, 110, 400, "U.03"), (340, 340, 360, 350, "25m²")]
    got = envelope_of_printed_units({"status": "ABSTAINED"}, drawings, words, mm_per_pt=50.0)
    assert got["status"] == "CANDIDATE" and got["dwellings_proved_by_printed_area"] == 2 and got["dwellings_shaded_alike"] == 1
    assert len(got["other_outer_rings_pdf_pts"]) == 1                     # the two either side of the wall are one outline
    assert abs(got["perimeter_m"] - (2 * (20.25 + 8.0) + 36.0)) < 0.1      # the bin room is in neither
    assert got["measured_to"] == "inside_face_of_the_outer_walls"
    lone = envelope_of_printed_units({"status": "ABSTAINED"}, drawings[:1], words[:2], mm_per_pt=50.0)
    assert lone["status"] == "ABSTAINED"                                     # one dwelling alone proves nothing


def test_a_size_printed_with_spaces_beside_a_window_gives_its_height():
    from pb_residential_opening_heights import heights_printed_beside
    words = [(100, 20, 110, 29, "2100"), (112, 20, 115, 29, "x"), (117, 20, 127, 29, "900"),
             (200, 20, 210, 29, "900"), (212, 20, 215, 29, "x"), (217, 20, 230, 29, "1500"),
             (324, 335, 332, 348, "600"), (324, 330, 332, 333, "x"), (324, 315, 332, 328, "1200")]      # turned: reads up the sheet
    window = lambda name, box, wide: {"opening_id": name, "opening_category": "window", "bounds_pdf_pts": box, "geometric_width_mm": wide}
    openings = [window("a", (100, 32, 126, 36), 900), window("b", (195, 32, 238, 36), 1500), window("c", (310, 314, 314, 348), 1200)]
    got = heights_printed_beside(openings, words, page_index=0)
    assert {k: v["height_mm"] for k, v in got.items()} == {"a": 2100, "b": 900, "c": 600}


def test_a_garage_door_the_plans_give_no_height_is_noted_at_2400():
    door = {"opening_id": "g1", "opening_category": "garage_door", "opening_height_mm": 2400, "opening_area_m2": 11.52,
            "height_evidence": {"height_source": "standard_garage_door_height"}}
    takeoff = {"openings": [door], "measurements": {"mm_per_pt": 35.0, "wall_measurements": {
        "total_gross_wall_area_m2": 80.0, "total_opening_deduction_m2": 11.52, "total_net_wall_area_m2": 68.48}}}
    row = next(r for r in build_takeoff_schedule(takeoff)["rows"] if r["key"] == "inner_wall")
    assert "Garage doors" in row["note"] and "2,400 mm" in row["note"]


def test_a_garage_door_label_gives_its_height_before_any_standard():
    from pb_residential_opening_heights import garage_door_heights_printed_beside as read
    door = {"opening_id": "g", "opening_category": "garage_door", "bounds_pdf_pts": (100, 100, 236, 105), "geometric_width_mm": 4800}
    code = [(150, 110, 166, 118, "2148"), (168, 110, 190, 118, "PANEL"), (192, 110, 205, 118, "LIFT")]
    assert read([door], code, page_index=2)["g"]["height_mm"] == 2100
    spaced = [(140, 110, 160, 118, "2,100"), (163, 110, 166, 118, "-"), (169, 110, 189, 118, "4,800"), (192, 110, 212, 118, "Panel")]
    assert read([door], spaced, page_index=2)["g"]["height_mm"] == 2100
    assert read([door], code[:1], page_index=2) == {}                                     # a bare number names no door
    assert read([dict(door, geometric_width_mm=2400)], code, page_index=2) == {}           # another door's label


def test_windows_along_one_wall_take_the_heights_of_the_one_elevation_row_that_repeats_them():
    from pb_residential_opening_heights import heights_along_a_wall_line as read
    # 1 pt = 50 mm; the outer wall is not traced, so the way the wall faces is not known
    places = {"a": (100, 118), "b": (150, 174), "c": (230, 242)}
    storey = {"page_index": 3, "mm_per_pt": 50.0, "openings": [
        {"opening_id": k, "opening_category": "window", "bounds_pdf_pts": (x0, 400, x1, 404)} for k, (x0, x1) in places.items()]}
    tall = {"a": 24, "b": 30, "c": 12}
    frames = [(x0 + 40, 200, x1 + 40, 200 + tall[k]) for k, (x0, x1) in places.items()]
    mirrored = [(600 - x1, 200, 600 - x0, 200 + tall[k]) for k, (x0, x1) in places.items()]
    sheet = lambda index, rows: {"page_index": index, "frames": rows, "home": None}
    for rows in (frames, mirrored):
        got = read([storey], [sheet(8, rows)])
        assert {k: got[(3, k)]["height_mm"] for k in places} == {"a": 1200, "b": 1500, "c": 600}
    assert read([storey], [sheet(8, frames[:2])]) == {}                                       # two places prove nothing
    other = [(x0, y0, x1, y1 + 8) for x0, y0, x1, y1 in frames]
    assert read([storey], [sheet(8, frames), sheet(9, other)]) == {}                          # two rows as good, with other heights
    band = [(x0, y0, x1, y0 + 7) for x0, y0, x1, _y1 in frames]
    assert read([storey], [sheet(8, band)]) == {}
    assert read([storey, {**storey, "page_index": 4}], [sheet(8, frames)]) == {}               # one row cannot be on two floors


def test_a_window_type_takes_the_one_height_its_tag_is_drawn_at():
    from pb_residential_opening_heights import heights_by_tag as read
    window = lambda name, x: {"opening_id": name, "opening_category": "window", "label": "W09", "bounds_pdf_pts": (x, 400, x + 18, 404)}
    tokens = [("W09", (x, 200, x + 12, 206)) for x in (100, 160, 220)]                        # the tags stand far from the windows
    storey = {"page_index": 3, "mm_per_pt": 50.0, "tokens": tokens, "home": None, "openings": [window("a", 100), window("b", 160), window("c", 220)]}
    frame = lambda x, high: (x, 100, x + 16.4, 100 + high)                                    # drawn 40 mm inside the opening each side
    sheet = lambda *frames: {"page_index": 8, "home": None, "frames": list(frames), "tokens": [("W09", (f[0] + 1, 102, f[0] + 12, 108)) for f in frames]}
    got = read([storey], [sheet(frame(300, 40), frame(500, 40))])
    assert {k[1]: r["height_mm"] for k, r in got.items()} == {"a": 2080, "b": 2080, "c": 2080}      # and the 80 mm of trim
    assert read([storey], [sheet(frame(300, 40), frame(500, 24))]) == {}                      # two sizes under one tag
    assert read([storey], [sheet(frame(300, 40))]) == {}                                      # drawn once, wanted three times


def _fill(x0, y0, x1, y1, grey):
    import fitz
    r = fitz.Rect(x0, y0, x1, y1)
    return {"type": "f", "fill": (grey, grey, grey), "color": None, "width": None, "rect": r, "items": [("re", r, 1)]}


def test_a_type_tag_finds_the_gap_of_its_scheduled_width_in_a_wall_painted_over_in_white():
    from pb_residential_wall_gap_openings import _types_not_placed, tagged_gaps_in_solid_walls, walls_as_painted
    # 1 pt = 50 mm: a 250 mm wall drawn as one dark bar, with a 1300 mm window and a 900 mm hatch laid over it in white
    drawn = [_fill(100, 200, 300, 205, .25), _fill(140, 200, 166, 205, 1.0), _fill(220, 200, 238, 205, 1.0)]
    walls = walls_as_painted(drawn, mm_per_pt=50.0)
    assert sorted(round(w.bounds[2] - w.bounds[0]) for w in walls) == [40, 54, 62]
    assert len(walls_as_painted(drawn[1:] + drawn[:1], mm_per_pt=50.0)) == 1               # white under the wall cuts nothing
    word = lambda text, x: (x - 6, 188, x + 6, 194, text, 0, 0, 0)
    read = lambda words, widths: tagged_gaps_in_solid_walls(walls, mm_per_pt=50.0, words=words, scheduled_widths=widths)
    got = read([word("WT02", 153), word("WT03", 229)], {"WT02": 1300.0, "WT03": 1540.0})
    assert [(o["label"], o["opening_category"], o["gap_width_mm"], o["width_mm"]) for o in got] == [("WT02", "window", 1300.0, 1300.0)]
    assert read([word("WT02", 153)], {}) == []                                              # the schedule gives the width, nothing else does
    lost = _types_not_placed([word("WT02", 153), word("WT03", 229)], got, None)
    assert lost == [{"kind": "window", "tags_printed": 2, "openings_read": 1, "tags": ["WT03"]}]


def test_a_schedule_of_types_gives_a_height_only_where_the_type_is_printed():
    from pb_residential_opening_heights import heights_from_schedule
    rows = {"DT06": {"width_mm": 3525.0, "height_mm": 3420.0, "frame_pdf_pts": [0, 0, 1, 1], "tags_on_frame": 1}}
    op = {"opening_id": "a", "opening_category": "sliding_door", "geometric_width_mm": 3520.0, "bounds_pdf_pts": (0, 0, 70, 5)}
    assert heights_from_schedule([op], rows, page_index=1, schedule_page_index=9) == {}
    assert heights_from_schedule([{**op, "label": "DT06"}], rows, page_index=1, schedule_page_index=9)[(1, "a")]["height_mm"] == 3420.0


def test_a_window_beside_any_type_tag_is_kept_and_one_beside_none_is_left_out(monkeypatch):
    import pb_residential_wall_gap_openings as gaps
    # 1 pt = 50 mm; three typed windows found by width, one read with a tag the schedule has no size for, and a shower screen
    glazed = lambda x: {"axis": "horizontal", "bounds_pdf_pts": [x, 200.0, x + 40.0, 205.0], "gap_width_mm": 2000.0, "wall_thickness_mm": 250.0,
                        "glazing_line_count": 2, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed"}
    monkeypatch.setattr(gaps, "detect_wall_gap_openings", lambda *a, **k: {"openings": [glazed(700), glazed(800)]})
    drawn = [_fill(100, 200, 640, 205, .25)] + [_fill(x, 200, x + 26, 205, 1.0) for x in (140, 240, 340)]
    word = lambda text, x: (x - 6, 188, x + 6, 194, text, 0, 0, 0)
    words = [word("WT02", 153), word("WT02", 253), word("WT02", 353), word("DT12", 720)]
    got = gaps.detect_drawn_plan_openings(drawn, mm_per_pt=50.0, tag_words=words, scheduled_widths={"WT02": 1300.0}, angled_walls=False)
    assert sorted(o["bounds_pdf_pts"][0] for o in got["openings"]) == [140.0, 240.0, 340.0, 700.0]
    assert [o["bounds_pdf_pts"][0] for o in got["windows_left_out_for_want_of_a_type"]] == [800.0]


def test_a_tagged_window_hard_against_a_corner_is_placed():
    from shapely.geometry import box

    from pb_residential_wall_gap_openings import tagged_gaps_in_solid_walls
    # 1 pt = 50 mm: a wall along the top, and a pier below it that stops 26 pt (1300 mm) short of the wall's underside
    walls = [box(100, 100, 300, 105), box(100, 131, 105, 200)]
    tag = [(88.0, 114.0, 94.0, 122.0, "WT02", 0, 0, 0)]
    (got,) = tagged_gaps_in_solid_walls(walls, mm_per_pt=50.0, words=tag, scheduled_widths={"WT02": 1300.0})
    assert got["bounds_pdf_pts"] == [100.0, 105.0, 105.0, 131.0] and got["label"] == "WT02"
    assert tagged_gaps_in_solid_walls(walls, mm_per_pt=50.0, words=tag, scheduled_widths={"WT02": 1500.0}) == []


def _two_flats():
    """1 pt = 50 mm. Two flats side by side, 10 m x 8 m and 10 m x 8 m outside, with a window in the front of each."""
    from shapely.geometry import box

    walls = [box(100, 100, 500, 105), box(100, 100, 105, 260), box(298, 100, 303, 260), box(495, 100, 500, 260),
             box(100, 255, 180, 260), box(206, 255, 380, 260), box(406, 255, 500, 260)]
    windows = [{"bounds_pdf_pts": [x, 255.0, x + 26.0, 260.0], "opening_category": "window", "label": "WT02"} for x in (180.0, 380.0)]
    words = [(150, 150, 160, 156, "APT", 0, 0, 0), (162, 150, 172, 156, "101", 0, 0, 1),
             (350, 150, 360, 156, "APT", 0, 0, 0), (362, 150, 372, 156, "102", 0, 0, 1)]
    return walls, windows, words


def test_a_floor_of_flats_that_prints_no_room_names_is_outlined_round_every_flat():
    from pb_residential_wall_envelope import envelope_round_named_dwellings
    walls, windows, words = _two_flats()
    got = envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, windows, words, mm_per_pt=50.0)
    assert (got["status"], got["perimeter_m"], got["footprint_area_m2"]) == ("CANDIDATE", 56.0, 160.0)
    balcony = [*words, (400, 200, 420, 206, "BALCONY", 0, 0, 0)]
    assert envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, windows, balcony, mm_per_pt=50.0)["status"] == "ABSTAINED"
    # one front window not read and nothing drawn in its place: that flat is open, so the floor is held
    assert envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, windows[:1], words, mm_per_pt=50.0)["status"] == "ABSTAINED"


def test_an_outline_that_cuts_off_a_room_or_a_flat_is_held():
    from shapely.geometry import box

    from pb_residential_wall_envelope import envelope_round_named_dwellings, leaves_a_dwelling_outside
    walls, windows, words = _two_flats()
    # a bedroom on the side with its corner open: its window stands beyond the closed line
    walls += [box(500, 100, 580, 105), box(575, 126, 580, 160)]
    beyond = {"bounds_pdf_pts": [575.0, 160.0, 580.0, 186.0], "opening_category": "window", "label": "WT03"}
    got = envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, [*windows, beyond], words, mm_per_pt=50.0)
    assert (got["status"], got["named_dwelling_reading"]) == ("ABSTAINED", "a_window_is_outside_the_line")
    # so does a piece of the flat's own shade
    shade = [dict(_fill(*at, .5), fill=(.5, .9, .9)) for at in ((303, 105, 495, 255), (500, 105, 575, 200))]
    got = envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, windows, words, mm_per_pt=50.0, drawings=shade)
    assert got["named_dwelling_reading"] == "part_of_a_shaded_dwelling_is_outside_the_line"
    one = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[100, 100], [303, 100], [303, 260], [100, 260], [100, 100]]}
    assert leaves_a_dwelling_outside(one, walls, words) and not leaves_a_dwelling_outside(one, walls, words[:2])


def test_a_sheet_of_shading_that_names_no_flat_or_room_is_not_joined_up(monkeypatch):
    import pytest

    import pb_residential_wall_envelope as envelope
    walls, windows, _words = _two_flats()
    monkeypatch.setattr(envelope, "_closed_along_the_walls", lambda *a, **k: pytest.fail("thousands of specks take an hour to join"))
    assert envelope.envelope_round_named_dwellings({"status": "ABSTAINED"}, walls, windows, [], mm_per_pt=50.0) == {"status": "ABSTAINED"}


def test_an_air_conditioner_and_a_window_label_are_not_flats_left_outside():
    from pb_residential_wall_envelope import leaves_a_dwelling_outside
    walls, _windows, _words = _two_flats()
    one = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[100, 100], [303, 100], [303, 260], [100, 260], [100, 100]]}
    indoor_unit = [(130, 150, 150, 156, "Indoor"), (152, 150, 162, 156, "Unit")]
    note = [(350, 150, 360, 156, "Unit"), (362, 150, 380, 156, "Deck")]
    assert not leaves_a_dwelling_outside(one, walls, [*indoor_unit, *note])
    labels = [w for x in (130, 350) for w in ((x, 150, x + 8, 156, "U2"), (x + 10, 150, x + 22, 156, "W09"))]
    assert not leaves_a_dwelling_outside(one, walls, labels)
    # the same flat named inside and beside it is still the one flat; another flat's name outside is not
    twice = [(x + d, 150, x + d + 8, 156, t) for x in (130, 350) for d, t in ((0, "UNIT"), (10, "2"))]
    assert not leaves_a_dwelling_outside(one, walls, twice)
    assert leaves_a_dwelling_outside(one, walls, [*twice[:3], (360, 150, 368, 156, "3")])


def test_a_wall_type_is_not_a_window_tag():
    from pb_residential_wall_gap_openings import _without_other_types
    words = [(0, 0, 10, 8, "WT17"), (20, 0, 30, 8, "W11"), (40, 0, 50, 8, "DT05"), (60, 0, 70, 8, "KITCHEN")]
    said = lambda widths: [w[4] for w in _without_other_types(words, widths)]
    assert said({"W11": 1450.0}) == ["W11", "KITCHEN"] == said(None)      # the set's schedule lists W11 and no such types
    assert said({"WT02": 1300.0}) == ["WT17", "W11", "DT05", "KITCHEN"]  # there they are the types of its windows and doors


def test_a_line_round_the_bathroom_alone_is_not_the_home():
    from pb_residential_wall_envelope import holds_only_a_corner_of_the_home as corner

    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [(0, 0), (100, 0), (100, 60), (0, 60)]}
    held = lambda names: corner(wall, names, mm_per_pt=35.278)
    bath, bed, kitchen = ("BATH", 50, 30), ("BED 2", -40, 30), ("KITCHEN", 50, -40)
    assert held([bath, bed, kitchen])
    assert not held([bath, bed, ("BED 1", 140, 30)])                      # one kind alone may be the next home's
    assert not held([bath, ("LIVING", 20, 20), bed, kitchen])             # a home, with another plan drawn beside it
    assert not held([bed, kitchen])                                       # nothing named inside: the names may not be this plan's
    assert not held([bath, ("BED 2", -400, 30), ("KITCHEN", 50, -400)])   # too far off to be the same home


def _bare(codes, wide=(1496.0, 596.0, 1796.0)):
    from pb_residential_opening_heights import heights_printed_beside
    ops = [{"opening_id": f"w{i}", "opening_category": "window", "gap_width_mm": w, "bounds_pdf_pts": [100.0, 100.0 * i, 140.0, 100.0 * i + 2]} for i, w in enumerate(wide)]
    words = [(113.0, 100.0 * i - 8, 127.0, 100.0 * i - 1, c) for i, c in enumerate(codes)]
    return {k: v["height_mm"] for k, v in heights_printed_beside(ops, words, page_index=0).items()}


def test_a_bare_code_against_each_window_gives_its_height():
    assert _bare(("1215", "0906", "1218")) == {"w0": 1200.0, "w1": 900.0, "w2": 1200.0}


def test_bare_figures_that_are_not_the_windows_widths_say_nothing():
    assert _bare(("1215", "3282", "4217")) == {}                # two are dimensions, and one alone is not enough


def test_a_lone_gate_past_the_house_does_not_hold_the_schedule():
    from pb_residential_takeoff_schedule import build_takeoff_schedule
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [200, 0], [200, 200], [0, 200], [0, 0]], "perimeter_m": 28.2, "footprint_area_m2": 49.8}
    bare = {"opening_id": "gap-opening-001", "opening_category": "door", "takeoff_width_mm": 820.0, "opening_height_mm": 2040.0, "bounds_pdf_pts": [500, 10, 504, 33]}
    def held(detector):
        rows = build_takeoff_schedule({"measurements": {"mm_per_pt": 35.278}, "complete_trades": {"slab_and_siteworks": {"total_slab_area_m2": 49.8}}, "openings": [bare]}, outer_wall=wall, openings=[{**bare, "detector": detector}])["rows"]
        return any("leaves out part of the building" in (r.get("note") or "") for r in rows)
    assert held("printed_size") and not held("swing_between_solid_wall_ends")
