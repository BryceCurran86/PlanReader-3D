"""A plan with no wall height cannot stand in 3D: the screen says so and what to do, and never offers an empty house as ready."""
from types import SimpleNamespace
from unittest.mock import Mock

import pb_vr_local_suite_server as suite
import pb_vr_ordered_geometry_exporter as exporter
import pb_whole_building_ui as ui


def plan(index, high=None):
    return {"page_index": index, "residential_review": {"heights_evidence": {"ceiling_height_mm": high}}}


def test_only_plans_without_a_height_are_named():
    assert exporter.no_3d_walls_message([plan(0, 2400)]) == ""
    one, two = exporter.no_3d_walls_message([plan(0, 2400), plan(3)]), exporter.no_3d_walls_message([plan(3), plan(4)])
    assert "PDF page 4," in one and "Use these wall heights" in one and "PDF pages 4, 5," in two
    assert exporter.source_wall_height_mm({"authenticated_ceiling_height_mm": 2700}) == 2700.0


def press(monkeypatch, pages, walls):
    made = Mock(return_value={"desktop_url": "d", "quest3_url": "q"})
    design = {"geometry": {"walls": walls}, "orderedGeometrySummary": {"storeyCount": 2, "pagesNotShown": [], "itemsNotShown": 0}}
    monkeypatch.setattr(exporter, "buildings_to_stack", lambda report: [pages])
    monkeypatch.setattr(ui, "building_in_3d", lambda *a: ({}, design))
    monkeypatch.setattr(ui, "whole_cost", lambda report: {})
    monkeypatch.setattr(suite, "publish_workspace_to_local_vr", made)
    monkeypatch.setattr("pb_company_plan.vr_not_included", lambda st: "")
    st = SimpleNamespace(session_state={}, button=lambda *a, **k: True, info=Mock(), error=Mock(), warning=Mock(), success=Mock())
    ui._whole_building_in_3d(st, {"pages": pages}, {"pages": pages}, "1", "k")
    return st, made


def test_a_building_with_no_walls_is_not_published(monkeypatch):
    st, made = press(monkeypatch, [plan(0), plan(1)], [])
    made.assert_not_called()
    assert "No wall height was found for PDF pages 1, 2" in st.error.call_args.args[0]


def test_a_storey_left_without_walls_is_named(monkeypatch):
    st, made = press(monkeypatch, [plan(0, 2400), plan(1)], [{"proposalId": "w"}])
    made.assert_called_once()
    assert "PDF page 2," in st.warning.call_args.args[0]
