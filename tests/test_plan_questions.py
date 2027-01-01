"""A floor plan on its own: what is asked, where the answers go, and how much of the house the plan gave."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import fitz
import pytest
from shapely.geometry import box

import pb_plan_questions as q
from pb_residential_roof_exterior_costing import extract_and_measure_roof_exterior_envelope
from pb_vr_ordered_geometry_exporter import _hipped_roofs

DIGEST = "a" * 64


def house(index=0, *, ceiling=None, basis="unresolved", roof=None, openings=(), cladding="unspecified_external_cladding", lost=0):
    return {"page_index": index, "status": "CANDIDATE", "regions": [{"area_m2": 90.0}],
            "exterior_wall_envelope": {"outer_ring_pdf_pts": [[0, 0], [1, 0], [1, 1]], "footprint_area_m2": 100.0},
            "residential_review": {"heights_evidence": {"ceiling_height_mm": ceiling, "ceiling_height_basis": basis},
                                   "drawn_opening_audit": {"abstained_arcs": [{"reason": "no_wall"}] * lost + [{"reason": "cupboard_door"}]},
                                   "roof_and_exterior": {"roof_and_drainage": {"roof_outline_basis": "outer_wall_line", **(roof or {})},
                                                         "external_finishes": {"primary_cladding_system": cladding}},
                                   "unified_nine_trade_takeoff": {"openings": list(openings)}}}


def opening(kind, source):
    return {"opening_category": kind, "opening_height_mm": 2040.0, "height_evidence": {"height_source": source}}


def asked(*pages):
    return [x["key"] for x in q.questions_for({"pages": list(pages)})]


def test_a_floor_plan_alone_is_asked_about_its_ceiling_roof_walls_and_openings():
    plan = house(openings=[opening("door", "standard_door_height_for_the_ceiling"), opening("window", "schedule")])
    assert asked(plan) == ["ceiling_mm", "roof_shape", "roof_pitch_deg", "eaves_mm", "outside_walls", "door_mm"]


def test_nothing_is_asked_that_the_drawings_say():
    plan = house(ceiling=2700.0, basis="printed", cladding="brick_veneer", openings=[opening("door", "schedule")],
                 roof={"main_pitch_degrees": 22.5, "eave_overhang_mm": 450, "roof_plan_reading": {"slopes": []}})
    assert asked(plan) == []
    share = q.share_from_the_plan([plan])
    assert share["percent"] == 100 and share["from_you"] == share["standard"] == share["missing"] == 0
    assert q.share_in_words(share) == "100% of this house came from the plan."


def test_an_answer_stays_on_the_list_and_counts_as_yours_not_the_plans():
    bare, told = house(), house(ceiling=2700.0, basis=q.ENTERED, roof={"main_pitch_degrees": 20.0, "eave_overhang_mm": 600,
                                                                     "roof_entered": {"shape": "hip", "pitch_deg": 20.0, "eaves_mm": 600}})
    assert asked(told)[:4] == ["ceiling_mm", "roof_shape", "roof_pitch_deg", "eaves_mm"]
    before, after = q.share_from_the_plan([bare]), q.share_from_the_plan([told])
    assert before["percent"] == after["percent"]                     # answering does not make the plan say more
    assert after["from_you"] > 0 and after["missing"] < before["missing"]


def test_doors_seen_and_not_placed_bring_the_share_down():
    doors = [opening("door", "schedule")]
    assert q.share_from_the_plan([house(openings=doors, lost=3)])["percent"] < q.share_from_the_plan([house(openings=doors)])["percent"]


def test_two_floors_can_have_their_own_ceiling_heights():
    keys = asked(house(3), house(4))
    assert keys[:3] == ["ceiling_mm", "ceiling_mm.3", "ceiling_mm.4"]
    assert q.wall_heights_from({"ceiling_mm": 2400.0, "ceiling_mm.4": 2700.0}, -1) == {-1: 2400.0, 4: 2700.0}


def test_answers_that_cannot_be_true_are_not_kept(tmp_path):
    q.save_house_answers(tmp_path, DIGEST, {"ceiling_mm": 24.0, "roof_shape": "dome", "eaves_mm": 0, "door_mm": True, "roof_pitch_deg": 22.5, "other": 1})
    assert q.saved_house_answers(tmp_path, DIGEST) == {"eaves_mm": 0.0, "roof_pitch_deg": 22.5}
    with pytest.raises(ValueError):
        q.save_house_answers(tmp_path, "../x", {})


def test_leaving_everything_on_not_sure_changes_nothing():
    st = SimpleNamespace(caption=Mock(), button=Mock(return_value=True), expander=MagicMock(), selectbox=lambda _l, names, index=0, **k: names[index],
                         number_input=lambda _l, value=None, **k: value)
    assert q.render_questions(st, {"pages": [house()]}, {}, "k") is None


def roof_of(tmp_path, text="", **answers):
    path = tmp_path / "plan.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((20, 20), "FLOOR PLAN " + text)
        doc.save(path)
    outline = box(100, 100, 100 + 10000 / 35.2778, 100 + 8000 / 35.2778)
    with q.house_answers(answers):
        out = extract_and_measure_roof_exterior_envelope(path, floor_plan_page_index=0, mm_per_pt=35.2778, footprint=outline, wall_height_mm=2700.0,
                                                         regions=[{"region_id": "r", "display_name": "LIVING", "polygon_pdf_pts": list(outline.exterior.coords)}])
    return out["roof_and_drainage"], out["external_finishes"]


def test_the_answers_measure_the_roof_only_where_the_plan_is_silent(tmp_path):
    bare, _ = roof_of(tmp_path)
    assert bare["sloped_main_roof_sheeting_area_m2"] is None and "roof_entered" not in bare
    told, walls = roof_of(tmp_path, roof_shape="hip", roof_pitch_deg=30.0, eaves_mm=500.0, outside_walls="brick_veneer")
    assert told["sloped_main_roof_sheeting_area_m2"] == pytest.approx(11 * 9 / 0.8660254, rel=1e-3)
    assert told["roof_entered"] == {"eaves_mm": 500, "pitch_deg": 30.0, "shape": "hip"} and told["eave_overhang_basis"] == q.ENTERED
    assert told["status"] != "MEASURED" and walls["primary_cladding_system"] == "brick_veneer" and walls["cladding_basis"] == q.ENTERED
    printed, _ = roof_of(tmp_path, "22.5° ROOF PITCH", roof_pitch_deg=30.0)
    assert printed["main_pitch_degrees"] == 22.5 and "pitch_deg" not in (printed.get("roof_entered") or {})


@pytest.mark.parametrize("kind", ["hip", "skillion", "flat"])
def test_the_roof_in_3d_is_the_shape_that_was_answered(kind):
    ring = [(0, 0), (10, 0), (10, 8), (0, 8)]
    walls = [{"levelId": "level-1", "start": list(a), "end": list(b), "heightM": 2.7, "assembly": {"sourceRole": "exterior"}} for a, b in zip(ring, ring[1:] + ring[:1])]
    sections = _hipped_roofs(walls, ["level-1"], 20.0, 0.5, kind=kind)["sections"]
    assert [s["kind"] for s in sections] == [kind] and (sections[0]["width"], sections[0]["depth"]) == (11.0, 9.0)


def test_a_skillion_over_an_l_shaped_house_is_one_slope():
    ring = [(0, 0), (16, 0), (16, 6), (7, 6), (7, 12), (0, 12)]
    walls = [{"levelId": "level-1", "start": list(a), "end": list(b), "heightM": 2.7, "assembly": {"sourceRole": "exterior"}} for a, b in zip(ring, ring[1:] + ring[:1])]
    sections = _hipped_roofs(walls, ["level-1"], 10.0, 0.0, kind="skillion")["sections"]
    assert len(sections) > 1 and len({s["ridge"] for s in sections}) == 1
    slope, run = 0.17632698, "z" if sections[0]["ridge"] == "x" else "x"
    assert len({round(s["y"] - s[run] * slope, 2) for s in sections}) == 1           # all in the same plane
