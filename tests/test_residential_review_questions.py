import copy

from pb_residential_review_questions import MOST_QUESTIONS, answer_to, review_questions, save_answer, saved_answers, with_answers
from pb_residential_takeoff_schedule import build_takeoff_schedule, overlapping_spaces

HELD = "Needs review"


def row(key, section, note="", *, status=HELD, of="", quantity=10.0, kind=None):
    return {"key": key, "section": section, "item": key, "quantity": quantity, "unit": "m²", "trades": [], "kind": kind or ("part" if of else "total"), "of": of,
            "status": status, "note": note}


def report_of(rows, **schedule):
    costs = {"lines": [{"rate_key": "x", "check_first": f"{r['note']}"} for r in rows if r["note"]]}
    return {"pages": [{"page_index": 2, "residential_review": {"unified_nine_trade_takeoff": {"schedule": {"rows": rows, **schedule}, "live_trade_costing": costs}}}]}


def many():
    return [row("floor", "Floors", "4.0 m² of floor inside the house is in no room, so this total may be short"),
            row("inner_wall", "Internal walls", "2 openings have no height on the plans, so nothing is taken out for them. The plan tags 9 doors and 5 were read"),
            row("inner_wall.dry", "Internal walls", of="inner_wall"),
            row("roof", "Roof", "This set has more than one floor plan and no stair shows how they stand on each other"),
            row("fascia", "Roof"), row("inner_wall.tiled", "Internal walls", "full height tiles in bath per drawings", of="floor", quantity=4.0),
            row("electrical", "Electrical and plumbing", "Counted from labels on the plan"), row("electrical.light", "Electrical and plumbing", of="electrical"),
            row("skirting", "Skirting, architraves and cornice", status="Measured")]


def test_every_held_row_is_behind_one_of_at_most_five_questions():
    report = report_of(many(), storeys_may_overlap=True)
    asked = review_questions(report)
    assert len(asked) == MOST_QUESTIONS == len({q["topic"] for q in asked})
    behind = {r["key"] for q in asked for r in q["rows"]}
    assert behind == {r["key"] for r in many() if r["status"] == HELD}
    waits = {q["topic"]: {r["key"] for r in q["rows"]} for q in asked}
    assert waits["heights"] == {"inner_wall", "inner_wall.dry"} and "inner_wall" in waits["plan"]
    assert waits["storeys"] == {"roof", "fascia"}


def test_a_row_waiting_on_two_things_is_settled_when_both_are():
    report = report_of(many(), storeys_may_overlap=True)
    by = {q["topic"]: q for q in review_questions(report)}
    one = with_answers(copy.deepcopy(report), {"plan": answer_to(by["plan"])})
    rows = {r["key"]: r["status"] for r in one["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"]}
    assert rows["floor"] == "Confirmed by you" and rows["inner_wall"] == HELD and rows["skirting"] == "Measured"
    every = with_answers(copy.deepcopy(report), {t: answer_to(q) for t, q in by.items()})
    assert review_questions(every) == []
    assert not any("check_first" in line for line in every["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["live_trade_costing"]["lines"])


def test_an_answer_lapses_when_the_quantity_changes_and_a_missing_quantity_is_never_settled():
    rows = [row("floor", "Floors", "4.0 m² of floor inside the house is in no room"), row("slab", "Slab", "The outside wall did not close", quantity=None)]
    report = report_of(rows)
    answer = {"plan": answer_to(review_questions(report)[0])}
    changed = copy.deepcopy(report)
    changed["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"][0]["quantity"] = 11.0
    assert [r["key"] for r in review_questions(with_answers(changed, answer))[0]["rows"]] == ["floor", "slab"]
    assert [r["key"] for r in review_questions(with_answers(copy.deepcopy(report), answer))[0]["rows"]] == ["slab"]


def test_answers_are_kept_for_one_drawing(tmp_path):
    save_answer(tmp_path, "a" * 64, "plan", {"2|floor": 10.0})
    save_answer(tmp_path, "a" * 64, "counts", {"2|electrical": 4.0})
    assert saved_answers(tmp_path, "a" * 64) == {"plan": {"2|floor": 10.0}, "counts": {"2|electrical": 4.0}} and saved_answers(tmp_path, "b" * 64) == {}


def room(rid, name, x0, y0, x1, y1, holes=()):
    return {"region_id": rid, "display_name": name, "labels": [name], "role": "named_region", "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "interior_hole_rings_pdf_pts": list(holes)}


def test_a_room_standing_in_a_hole_of_another_shares_no_floor_with_it():
    hole = [[40, 40], [60, 40], [60, 60], [40, 60]]
    entry = room("b", "ENTRY", 40, 40, 60, 60)
    assert overlapping_spaces([room("a", "LIVING", 0, 0, 100, 100, [hole]), entry], ["a", "b"], 100.0) == []
    assert overlapping_spaces([room("a", "LIVING", 0, 0, 100, 100), entry], ["a", "b"], 100.0)[0]["shared_floor_m2"] == 4.0


def _walls(width_mm):
    takeoff = {"measurements": {"mm_per_pt": 100.0, "wall_measurements": {"total_net_wall_area_m2": 400.0, "total_gross_wall_area_m2": 440.0, "total_opening_deduction_m2": 40.0,
                                                                         "internal_dry_plasterboard_net_m2": 400.0}},
               "openings": [{"opening_id": "w1", "opening_category": "window", "takeoff_width_mm": width_mm}]}
    return {r["key"]: r for r in build_takeoff_schedule(takeoff)["rows"]}


def test_a_window_with_no_height_holds_the_walls_only_when_it_could_matter():
    small, big = _walls(900.0), _walls(6000.0)
    assert small["inner_wall"]["status"] == small["inner_wall.dry"]["status"] == "Estimate" and "no more than" in small["inner_wall"]["note"]
    assert big["inner_wall"]["status"] == HELD


def test_wet_rooms_are_tiled_to_the_height_entered_only_where_the_plans_say_nothing(tmp_path):
    import fitz

    from pb_residential_complete_trades import compute_wall_tiling_painting_and_cladding_split, wall_tile_height_entered

    def split(text, height):
        path = tmp_path / f"{len(text)}.pdf"
        with fitz.open() as doc:
            doc.new_page().insert_text((40, 40), text)
            doc.save(path)
        walls = {"internal_wet_area_net_m2": 60.0, "internal_dry_plasterboard_net_m2": 200.0, "internal_garage_net_m2": 0.0, "total_net_wall_area_m2": 260.0}
        with wall_tile_height_entered(height):
            return compute_wall_tiling_painting_and_cladding_split(path, wall_measurements=walls, wall_height_mm=2400.0)

    assert split("GROUND FLOOR", None)["internal_wall_tiling_m2"] == 0.0
    entered = split("GROUND FLOOR", 1200.0)
    assert entered["internal_wall_tiling_m2"] == 30.0 and entered["total_internal_wall_painting_m2"] == 230.0
