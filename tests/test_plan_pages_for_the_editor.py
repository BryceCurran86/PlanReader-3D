"""The note the 3D editor uses to know which plan pages are missing, and which sizes nobody printed."""
import pb_vr_ordered_geometry_exporter as exporter
from pb_plan_pages_for_the_editor import pages_in_the_set, plan_pages_for_the_editor, sizes_not_read


def opening(name, **more):
    return {"opening_id": name, "takeoff_width_mm": 900, "opening_height_mm": 1200, "height_evidence": {"height_source": "printed_size"}, **more}


def page(openings, index=2):
    return {"page_index": index, "residential_review": {"unified_nine_trade_takeoff": {"openings": openings}}}


def test_pages_are_listed_by_title_and_a_measured_plan_is_a_floor_plan():
    report = {"drawing_set_registration": {"sheets": [
        {"page_index": 0, "page_title": "COVER SHEET", "page_kinds": ["register"]},
        {"page_index": 2, "title": "GROUND", "sheet_role": "unproven", "classification": "floor_plan"},
        {"page_index": 3, "page_title": "DETAILS", "sheet_role": "other_drawing"},
    ]}}
    assert pages_in_the_set(report) == [
        {"page": 1, "title": "COVER SHEET", "kinds": ["register"]},
        {"page": 3, "title": "GROUND", "kinds": ["floor_plan"]},
        {"page": 4, "title": "DETAILS", "kinds": []},
    ]


def test_no_list_of_pages_is_not_the_same_as_no_pages():
    assert pages_in_the_set(None) is None
    assert pages_in_the_set({"drawing_set_registration": {"sheets": []}}) is None


def test_only_sizes_nobody_printed_are_named():
    found = sizes_not_read(page([
        opening("read"),
        opening("no-width", takeoff_width_mm=None),
        opening("no-height", opening_height_mm=None),
        opening("usual", opening_height_mm=2040, height_evidence={"height_source": "standard_door_height"}),
    ]))
    assert set(found) == {"no-width", "no-height", "usual"}
    assert "2,040 mm" in found["usual"]


def test_sizes_keep_step_with_the_storeys_and_nothing_unproven_is_called_read(monkeypatch):
    monkeypatch.setattr(exporter, "takeoff_reference", lambda pages, design: {"storeys": [{"page": 5}, {"page": 3}]})
    pages = [page([opening("upper", opening_height_mm=None)], 2), page([opening("lower", takeoff_width_mm=None)], 4)]
    note = plan_pages_for_the_editor(None, pages, {})
    assert [set(s) for s in note["sizesNotRead"]] == [{"lower"}, {"upper"}]
    assert not (note["wallHeightRead"] or note["slabThicknessRead"] or note["roofRead"])
    assert note["pages"] is None and note["unhostedOpenings"] == 0
    summary = {"heightAuthority": "authenticated_source_height", "slabThicknessAuthority": "documented", "roofAuthority": "authenticated_pitch", "servicesNotPlaced": 2}
    note = plan_pages_for_the_editor(None, pages, {"orderedGeometrySummary": summary})
    assert note["wallHeightRead"] and note["slabThicknessRead"] and note["roofRead"] and note["servicesNotPlaced"] == 2
