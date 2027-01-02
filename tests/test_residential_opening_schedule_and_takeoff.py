"""What the door and window schedules say of each tag, and what each opening needs."""
import fitz
import pytest

from pb_residential_opening_heights import elevation_to_plan_scale
from pb_residential_opening_schedule import entries_on, say_on_openings, schedule_for, what_it_says
from pb_residential_heights_ceilings import read_labelled_height_spans
from pb_residential_opening_takeoff import (add_opening_rows, doors_by_their_schedule, frames_joined, hardware, note_frames_side_by_side,
                                            note_the_schedule_check, schedule_against_plan)
from pb_residential_pictured_elevations import is_pictured, pictured_frames


def _put(page, rows, x=60, y=100, dx=90, dy=16):
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if cell:
                page.insert_text((x + c * dx, y + r * dy), cell, fontsize=8)


def _page():
    return fitz.open().new_page(width=842, height=595)


BY_LINE = [["Number", "Type", "Glass", "Height", "Width"], ["01", "AW", "Clear", "2000", "1800"], ["02", "FW", "Opaque", "400", "1800"], ["03", "SD", "Clear", "2100", "3000"]]


def test_one_entry_to_a_line_with_bare_numbers():
    page = _page()
    page.insert_text((60, 80), "Window Schedule", fontsize=9)
    _put(page, BY_LINE)
    assert entries_on(page.get_text("words")) == {"W1": {"opens": "awning", "glass": "clear"}, "W2": {"opens": "fixed", "glass": "obscure"}, "W3": {"opens": "sliding", "glass": "clear"}}


def test_one_entry_to_a_column_and_a_2d_symbol_line_is_not_a_window():
    page = _page()
    page.insert_text((60, 80), "WINDOW SCHEDULE", fontsize=9)
    _put(page, [["ID", "W01", "W02", "W03"], ["Height", "1200", "1200", "600"], ["Width", "2100", "900", "900"], ["2D Symbol"], ["Operation", "AWNING", "FIXED", "LOUVRE"],
                ["Glass", "CLEAR", "OBSCURE", "CLEAR"]])
    found = entries_on(page.get_text("words"))
    assert found == {"W1": {"opens": "awning", "glass": "clear"}, "W2": {"opens": "fixed", "glass": "obscure"}, "W3": {"opens": "louvre", "glass": "clear"}}


def test_tags_scattered_over_a_plan_are_no_schedule():
    page = _page()
    for n, (x, y) in enumerate(((100, 100), (100, 240), (100, 400), (300, 180))):
        page.insert_text((x, y), f"W0{n + 1}", fontsize=8)
    page.insert_text((140, 250), "SLIDING DOOR", fontsize=8)
    assert entries_on(page.get_text("words")) == {}


def test_fire_rating_is_read_and_a_door_called_fd01_is_not_one():
    assert what_it_says("SOLID CORE FRL -/60/30")["fire_rating"] == "-/60/30"
    assert "fire_rating" not in what_it_says("FD01 HINGED TIMBER")


def test_schedules_that_disagree_on_a_tag_say_nothing_of_it(tmp_path):
    doc = fitz.open()
    doc.new_page()
    for glass in ("Clear", "Opaque"):
        page = doc.new_page(width=842, height=595)
        page.insert_text((60, 80), "Window Schedule", fontsize=9)
        _put(page, [BY_LINE[0], ["01", "AW", glass, "2000", "1800"], *BY_LINE[2:]])
    doc.save(tmp_path / "set.pdf")
    found = schedule_for(tmp_path / "set.pdf", 0, (0,))
    assert set(found) == {"W2", "W3"} and found["W3"]["schedule_page"] == 2
    ops = [{"label": "W03"}, {"label": "W01"}]
    assert say_on_openings(ops, found) == 1 and ops[0]["schedule"]["opens"] == "sliding"


def test_a_passage_tagged_as_a_door_on_the_schedule_is_that_door():
    out = doors_by_their_schedule([{"opening_category": "open_passage", "label": "GD05"}, {"opening_category": "open_passage", "label": None}, {"opening_category": "window", "label": "GD05"}],
                                  {"GD5": {"opens": "cavity slider"}})
    assert [o["opening_category"] for o in out] == ["cavity_slider", "open_passage", "window"]


OPENINGS = [
    {"opening_category": "window", "wall_location": "external", "takeoff_width_mm": 1800.0, "opening_height_mm": 1200.0, "opening_area_m2": 2.16, "sill_height_mm": 900.0, "label": "W01"},
    {"opening_category": "sliding_door", "wall_location": "external", "takeoff_width_mm": 2400.0, "opening_height_mm": 2100.0, "opening_area_m2": 5.04, "label": "D09"},
    {"opening_category": "door", "wall_location": "internal", "takeoff_width_mm": 820.0, "opening_height_mm": 2040.0, "adjacent_room_names": ["BATH"], "label": "D02"},
    {"opening_category": "door", "wall_location": "external", "takeoff_width_mm": 1640.0, "opening_height_mm": 2040.0, "label": "D01"},
    {"opening_category": "cavity_slider", "wall_location": "internal", "takeoff_width_mm": 820.0, "opening_height_mm": 2040.0},
]


def test_hinges_handles_reveals_and_sills():
    h = hardware(OPENINGS)
    assert (h["butt_hinges"], h["lift_off_hinges"], h["entrance_sets"], h["privacy_sets"], h["passage_sets"], h["cavity_kits"]) == (6, 3, 1, 1, 1, 1)
    assert h["reveals_lm"] == pytest.approx(2 * (1.8 + 1.2) + 2 * 2.1 + 2.4)
    assert h["sills_lm"] == pytest.approx(1.8)
    assert h["flashing_lm"] == pytest.approx(2 * 1.8 + 2.4 + 1.64)


def _rows(openings):
    rows = []

    def add(key, section, item, quantity, unit, trades, *, kind="total", of=None, status="Measured", note="", always=False):
        if quantity:
            rows.append({"key": key, "quantity": quantity, "status": status, "note": note, "of": of})

    checks = add_opening_rows(add, openings, measured="Measured", estimate="Estimate", review="Needs review")
    return {r["key"]: r for r in rows}, checks


def test_glass_by_type_adds_up_and_a_window_with_no_height_holds_it():
    ops = [dict(OPENINGS[0], schedule={"opens": "awning", "glass": "obscure"}), OPENINGS[1]]
    rows, checks = _rows(ops)
    assert rows["glass"]["quantity"] == pytest.approx(7.2) and rows["glass"]["status"] == "Measured"
    assert rows["glass.obscure"]["quantity"] == pytest.approx(2.16) and rows["glass.not_stated"]["quantity"] == pytest.approx(5.04)
    assert all(c["passed"] for c in checks)
    held, _ = _rows([*ops, {"opening_category": "window", "wall_location": "external", "takeoff_width_mm": 900.0}])
    assert held["glass"]["status"] == held["reveals"]["status"] == "Needs review" and held["glass"]["note"].startswith("1 more has no height")


def test_the_schedule_is_checked_against_the_plans():
    found = schedule_against_plan(OPENINGS, ["W01", "W02", "D01", "D02"], ["W01", "D01", "D02", "D09"])
    assert found == {"listed_not_drawn": ["W2"], "drawn_not_listed": ["D9"]}
    rows = [{"key": "openings", "note": ""}]
    note_the_schedule_check(rows, found)
    assert rows[0]["note"] == "On the schedule and on no floor plan: W2. On this plan and not on the schedule: D9"
    # a schedule for something else says nothing
    assert schedule_against_plan(OPENINGS, ["W20", "W21", "W22"], ["W01"])["listed_not_drawn"] == []


def test_an_elevation_at_half_the_plans_scale_is_doubled():
    words = lambda t: [(0, 0, 0, 0, w) for w in t.split()]
    plan = 100 * 25.4 / 72
    assert elevation_to_plan_scale(words("NORTH ELEVATION 1 : 200"), plan) == pytest.approx(2.0)
    assert elevation_to_plan_scale(words("ELEVATION 1:100"), plan) == 1.0
    assert elevation_to_plan_scale(words("1:100 1:200"), plan) == 1.0
    assert elevation_to_plan_scale(words("1:200"), plan * 1.06) == 1.0


def test_a_sidelight_goes_with_its_door_and_a_window_further_along_does_not():
    mm = 35.278
    ops = [{"opening_id": "d", "opening_category": "door", "wall_location": "external", "bounds_pdf_pts": [100, 100, 127, 107], "takeoff_width_mm": 950.0},
           {"opening_id": "s", "opening_category": "window", "wall_location": "external", "bounds_pdf_pts": [130, 100, 144, 107], "takeoff_width_mm": 500.0},
           {"opening_id": "w", "opening_category": "window", "wall_location": "external", "bounds_pdf_pts": [170, 100, 220, 107], "takeoff_width_mm": 1800.0},
           {"opening_id": "x", "opening_category": "window", "wall_location": "external", "bounds_pdf_pts": [222, 100, 272, 107], "takeoff_width_mm": 1800.0}]
    note_frames_side_by_side(ops, mm)
    lights, joined = frames_joined(ops)
    assert [o["opening_id"] for o in lights] == ["s"] and joined == 2


def _picture_sheet(tmp_path, rail=False):
    """An elevation that is only a picture: a white wall, a window with a double frame, and a door that a rail may cross."""
    import cv2
    import numpy as np
    z = 4.0                                                        # pixels to a point, 1:100
    img = np.full((1600, 2400, 3), 250, np.uint8)
    px = lambda mm: int(mm / 35.278 * z)

    def box(x, y, w, h, t=2):
        cv2.rectangle(img, (px(x), px(y)), (px(x + w), px(y + h)), (40, 40, 40), t)
    box(2000, 3000, 1800, 1200); box(2060, 3060, 1680, 1080)
    box(8000, 3000, 2400, 2100); box(8060, 3060, 2280, 1980)
    if rail:
        cv2.line(img, (px(5000), px(4100)), (px(14000), px(4100)), (40, 40, 40), 3)
        for x in range(5000, 14000, 120):
            cv2.line(img, (px(x), px(4100)), (px(x), px(5100)), (40, 40, 40), 1)
    cv2.imwrite(str(tmp_path / "e.png"), img)
    page = fitz.open().new_page(width=600, height=400)
    page.insert_image(page.rect, filename=str(tmp_path / "e.png"))
    return page


def test_windows_are_measured_off_a_picture_and_a_door_behind_a_rail_is_never_cut_short(tmp_path):
    mm = 35.278
    sizes = lambda page: sorted((round((b[2] - b[0]) * mm, -2), round((b[3] - b[1]) * mm, -2)) for b in pictured_frames(page, mm))
    page = _picture_sheet(tmp_path)
    assert is_pictured(page) and sizes(page) == [(1800.0, 1200.0), (2400.0, 2100.0)]
    behind = sizes(_picture_sheet(tmp_path, rail=True))           # seen through the bars or not at all, never cut short at the rail
    assert (1800.0, 1200.0) in behind and all(h == 2100.0 for w, h in behind if w == 2400.0)


def test_a_ceiling_height_between_levels_with_their_names_written_out():
    page = _page()
    page.insert_text((100, 100), "CL", fontsize=8)
    page.insert_text((60, 168), "U1 Ground floor FFL", fontsize=8)
    page.insert_text((112, 143), "2400", fontsize=8, rotate=90)
    assert [(s["value_mm"], s["kind"], s["storey"]) for s in read_labelled_height_spans(page)] == [(2400, "ceiling", "G")]


def test_a_schedule_that_draws_each_window_gives_its_type_inside_the_frame():
    from pb_residential_opening_schedule import drawn_types

    rows = {t: {"frame_pdf_pts": [x, 100.0, x + 60.0, 200.0]} for t, x in (("W2", 0.0), ("SD1", 100.0), ("W1", 200.0), ("D1", 200.0), ("D2", 300.0), ("W9", 400.0))}
    at = lambda x, y: (x, y, x + 8.0, y + 6.0)
    tokens = [("AW", at(5, 105)), ("FG", at(5, 160)), ("SD", at(140, 105)), ("FG", at(205, 105)), ("DOOR LEAF", at(230, 105)), ("FG", at(340, 105)),
              ("CW", at(5, 250))]                                     # the legend, outside every frame
    said = drawn_types(rows, tokens)
    assert {t: v.get("opens") for t, v in said.items()} == {"W2": "awning", "SD1": "sliding", "W1": "fixed", "D2": None}
    assert said["D2"]["leaf"] == "glazed" and "D1" not in said and "W9" not in said


def test_a_door_sliding_between_two_rooms_is_glass_only_where_the_plans_say_so():
    from pb_residential_opening_takeoff import is_glazed
    inside = {"opening_category": "sliding_door", "wall_location": "internal", "adjacent_room_names": ["HALL", "L'DRY"]}
    assert not is_glazed(inside) and is_glazed({**inside, "schedule": {"glass": "clear"}}) and is_glazed({**inside, "schedule": {"leaf": "glazed"}})
    assert is_glazed({**inside, "wall_location": "external"}) and is_glazed({**inside, "opening_category": "window"})
