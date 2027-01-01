"""A floor plan that names itself nothing and prints no scale: taken as the plan, sized by its doors, then by one real length."""
import math

import fitz
import pytest

import pb_plan_questions as q
from pb_geometry_fixed_wall_pipeline import run_ordered_geometry
from pb_residential_scale_unprinted import scale_from_the_doors, scale_given, scales_given

PT = 72.0 / 25.4


def swings(ratio, widths):
    """Door swings of these widths as they are drawn at 1:ratio."""
    with fitz.open() as doc:
        page = doc.new_page(width=1190, height=842)
        for n, mm in enumerate(widths):
            r, x, y = mm / ratio * PT, 100.0 + 140.0 * n, 300.0
            k = 0.5522847 * r
            shape = page.new_shape()
            shape.draw_bezier((x + r, y), (x + r, y + k), (x + k, y + r), (x, y + r))
            shape.finish(color=(0, 0, 0), width=0.5, closePath=False)
            shape.commit()
        return page.get_drawings()


@pytest.mark.parametrize("ratio", [50, 100, 200])
def test_the_doors_give_the_scale_plans_are_drawn_at(ratio):
    read = scale_from_the_doors(swings(ratio, [820, 820, 720, 870]), true_paper=True)
    assert read["mm_per_pt"] == pytest.approx(ratio / PT, rel=1e-4) and read["doors"] == 4


def test_a_photo_is_not_snapped_to_a_drawn_scale_and_one_door_is_not_enough():
    drawn = swings(110, [820, 820, 820])
    assert scale_from_the_doors(drawn, true_paper=False)["mm_per_pt"] == pytest.approx(110 / PT, rel=0.01)
    assert scale_from_the_doors(swings(100, [820]), true_paper=True) is None


def bare_house(path, ratio=100.0, sheets=1):
    """Two rooms with painted walls and two hinged doors, and not a word about what the sheet is or what scale it is at."""
    s = PT / ratio
    wall = lambda page, *r: page.draw_rect(fitz.Rect(*(200 + v * s for v in r)), color=(0, 0, 0), fill=(0, 0, 0), width=0.1)
    with fitz.open() as doc:
        for _ in range(sheets):
            page = doc.new_page(width=1190, height=842)
            for r in ((0, 0, 12000, 200), (0, 7800, 2000, 8000), (2820, 7800, 12000, 8000), (0, 0, 200, 8000), (11800, 0, 12000, 8000),
                      (5900, 200, 6100, 3000), (5900, 3820, 6100, 7800)):
                wall(page, *r)
            for x, y, dx, dy in ((2000, 7800, 1, -1), (6100, 3000, 1, 1)):
                cx, cy, r = 200 + x * s, 200 + y * s, 820 * s
                k = 0.5522847 * r
                shape = page.new_shape()
                shape.draw_bezier((cx + dx * r, cy), (cx + dx * r, cy + dy * k), (cx + dx * k, cy + dy * r), (cx, cy + dy * r))
                shape.finish(color=(0, 0, 0), width=0.5, closePath=False)
                shape.draw_line((cx, cy), (cx, cy + dy * r) if dy < 0 else (cx + dx * r, cy))
                shape.finish(color=(0, 0, 0), width=0.5, closePath=False)
                shape.commit()
            page.insert_text((200 + 2000 * s, 200 + 4000 * s), "LIVING", fontsize=8)
            page.insert_text((200 + 8000 * s, 200 + 4000 * s), "BEDROOM", fontsize=8)
        doc.save(path)
    return path


def test_a_lone_unnamed_plan_is_read_and_one_length_sets_its_scale(tmp_path):
    report = run_ordered_geometry(bare_house(tmp_path / "bare.pdf"))
    page = report["pages"][0]
    assert report["page_selection"][0]["reason_code"] == "floor_plan_named_by_the_estimator" and page["status"] == "CANDIDATE"
    assert page["scale_confirmed_by"] is None
    rows = page["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"]
    assert all(r["status"] == "Needs review" for r in rows if r["quantity"] is not None and r["unit"] == "m²")      # nothing is measured off a door
    asked = [x["key"] for x in q.questions_for(report)]
    assert asked[0] == "house_width_m.0" and "plan_page" not in asked

    answers = q.clean_answers(q._with_scales({"house_width_m.0": 18.0}, {}, report))
    assert answers["mm_per_pt.0"] == pytest.approx(1.5 * 100 / PT, rel=0.02)
    with scales_given(q.scales_from(answers)):
        again = run_ordered_geometry(tmp_path / "bare.pdf")["pages"][0]
    assert again["scale_confirmed_by"] == q.ENTERED and again["mm_per_pt"] == pytest.approx(answers["mm_per_pt.0"], rel=1e-5)
    # taking the answer away takes its scale away with it
    assert q._with_scales({"mm_per_pt.0": 52.0}, answers, report) == {}


def test_a_set_that_names_no_floor_plan_asks_which_page_it_is(tmp_path):
    report = run_ordered_geometry(bare_house(tmp_path / "two.pdf", sheets=2))
    assert not report["pages"] and [x["key"] for x in q.questions_for(report)] == ["plan_page"]


def test_scales_that_cannot_be_are_ignored():
    with scales_given({0: 0.1, 1: 35.0}):
        assert scale_given(0) is None and scale_given(1) == 35.0
    assert scale_given(1) is None and math.isclose(25.4 / 72 * 100, 100 / PT)


def test_a_brochures_small_plans_are_left_out_of_a_set_with_a_scale():
    from pb_residential_scale_unprinted import sheets_to_leave_out

    small = {"page_index": 2, "status": "CANDIDATE", "regions": [{}], "scale_set_by_dimensions": {"basis": "usual_door_width"}}
    floor = {"page_index": 17, "status": "CANDIDATE", "regions": [{}]}
    assert sheets_to_leave_out([small, floor]) == {2}
    assert sheets_to_leave_out([small, {**small, "page_index": 3}]) == set(), "nothing better in the set: both are read, and held"
    assert sheets_to_leave_out([small, {**floor, "status": "ABSTAINED"}]) == set()
