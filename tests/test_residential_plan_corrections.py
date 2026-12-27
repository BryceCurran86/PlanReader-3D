import copy

import fitz
import pytest

import pb_plan_editor_ui as editor
from pb_residential_plan_corrections import (
    corrected_openings, corrected_outer_wall, corrected_rooms, key_of, plan_corrections, plans_set_apart, save_corrections, saved_corrections, straightened)

MM = 50.0      # one point is 50 mm
RING = [[0, 0], [200, 0], [200, 160], [0, 160]]


def window(x=60.0):
    return {"opening_id": "w1", "opening_category": "window", "kind": "window", "bounds_pdf_pts": [x, -1.0, x + 24.0, 1.0], "axis": "horizontal", "wall_thickness_mm": 100.0, "label": "W1"}


def page():
    return {"page_index": 3, "mm_per_pt": MM, "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": RING}, "openings": [window()],
            "regions": [{"region_id": "a", "display_name": "LIVING", "labels": ["LIVING"], "role": "named_region", "area_m2": 60.0, "polygon_pdf_pts": [[2, 2], [198, 2], [198, 158], [2, 158]]}]}


def test_with_no_corrections_nothing_is_touched():
    wall, openings, rooms = {"status": "ABSTAINED"}, [window()], page()["regions"]
    assert corrected_outer_wall(wall, 3, MM) is wall and corrected_openings(openings, 3, MM) == openings and corrected_rooms(rooms, 3, MM) == rooms


def test_the_drawn_wall_gives_the_length_and_the_area():
    with plan_corrections({"3": {"outline": [[[0, 0], [240, 1], [240, 160], [0, 160]]]}}):
        wall = corrected_outer_wall({"status": "ABSTAINED", "perimeter_m": 9.0}, 3, MM)
        assert corrected_outer_wall({"status": "ABSTAINED"}, 4, MM) == {"status": "ABSTAINED"}
    assert wall["status"] == "CANDIDATE" and wall["perimeter_m"] == pytest.approx(39.95, abs=0.06) and wall["footprint_area_m2"] == pytest.approx(95.7, abs=0.4)
    assert wall["quantity_authorized"] is False


def test_a_crossed_outline_is_refused():
    with plan_corrections({"3": {"outline": [[[0, 0], [100, 100], [100, 0], [0, 100]]]}}), pytest.raises(ValueError):
        corrected_outer_wall({}, 3, MM)


def test_an_opening_is_taken_out_and_another_put_in_between_the_wall_faces():
    lines = [((80, -1), (100, -1)), ((80, 1), (100, 1)), ((130, -1), (200, -1)), ((130, 1), (200, 1))]
    change = {"openings_removed": [[72.0, 0.0]], "openings_added": [{"kind": "door", "a": [100, 0.3], "b": [130, 0.2], "height_mm": 2100}]}
    with plan_corrections({"3": change}):
        got = corrected_openings([window()], 3, MM, lines)
    assert [o["opening_category"] for o in got] == ["door"] and got[0]["bounds_pdf_pts"] == [100.0, -1.0, 130.0, 1.0]
    assert got[0]["gap_width_mm"] == 1500.0 and got[0]["height_mm"] == 2100.0


def test_a_drawn_room_takes_its_floor_from_the_one_it_is_drawn_over():
    with plan_corrections({"3": {"rooms": [{"name": "study", "points": [[2, 2], [62, 2], [62, 158], [2, 158]]}]}}):
        rooms = corrected_rooms(page()["regions"], 3, MM)
    assert {r["display_name"]: round(r["area_m2"], 1) for r in rooms} == {"LIVING": 53.0, "STUDY": 23.4}


def test_each_plan_of_a_shared_sheet_has_its_own_corrections():
    with plan_corrections({"3.2": {"openings_removed": [[72.0, 0.0]]}}), plans_set_apart({0: (3, 1), 1: (3, 2)}):
        assert len(corrected_openings([window()], 0, MM)) == 1 and corrected_openings([window()], 1, MM) == []
    assert key_of(3) == "3" and key_of(3, 2) == "3.2"


def test_nearly_level_walls_are_made_level():
    assert straightened([[0, 0], [100, 2], [100, 80], [0, 80]])[0][1] == straightened([[0, 0], [100, 2], [100, 80], [0, 80]])[1][1]


def test_corrections_are_kept_for_one_drawing(tmp_path):
    save_corrections(tmp_path, "a" * 64, {"3": {"openings_removed": [[1, 2]]}, "4": {}})
    assert saved_corrections(tmp_path, "a" * 64) == {"3": {"openings_removed": [[1, 2]]}} and saved_corrections(tmp_path, "b" * 64) == {}


def shapes():
    view = fitz.Rect(-20, -20, 220, 180)
    return page(), view, editor.shapes_for(page(), view, {})


def test_an_untouched_plan_keeps_nothing():
    p, view, before = shapes()
    assert [s["id"] for s in before] == ["wall:0", "opening:0"] and editor.change_from(copy.deepcopy(before), before, p, view, {}) == {}


def test_what_is_dragged_and_deleted_on_screen_is_what_the_reader_is_given():
    p, view, before = shapes()
    now = copy.deepcopy(before)
    for corner in now[0]["points"][1:3]:
        corner[0] += 100.0 * 20 / view.width            # the right hand wall, one metre out
    change = editor.change_from(now[:1], before, p, view, {})
    assert change["openings_removed"] == [[72.0, 0.0]] and change["outline"][0][1] == [220.0, 0.0]
    editor.check_change(change, MM)
    moved = copy.deepcopy(before)
    moved[1]["x1"] += 100.0 * 10 / view.width
    moved[1]["x2"] += 100.0 * 10 / view.width
    change = editor.change_from(moved, before, p, view, {})
    assert "outline" not in change and change["openings_added"] == [{"kind": "window", "a": [70.0, 0.0], "b": [94.0, 0.0], "label": "W1"}]
