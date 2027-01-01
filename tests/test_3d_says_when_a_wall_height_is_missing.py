"""A plan with no wall height stands in 3D at 2,400 mm, always said to be assumed, and the take-off never measures with it."""
import copy
import http.server
import json
import threading
import urllib.request
from types import SimpleNamespace
from unittest.mock import Mock

import pb_vr_local_suite_server as suite
import pb_vr_ordered_geometry_exporter as exporter
import pb_whole_building_ui as ui


def plan(index, high=None):
    return {"page_index": index, "source_sha256": "f" * 64, "wall_inventory_sha256": "e" * 64, "status": "CANDIDATE", "openings": [],
            "regions": [{"region_id": "r1", "display_name": "LIVING", "role": "named_region", "holes_pdf_pts": [],
                         "polygon_pdf_pts": [[20.0, 20.0], [180.0, 20.0], [180.0, 140.0], [20.0, 140.0]]}],
            "residential_review": {"dimension_authority": {"mm_per_pt": 35.2778}, "heights_evidence": {"ceiling_height_mm": high},
                                   "measurements": {"floor_measurements": []}, "opening_completeness_audit": {"openings": []}}}


def house(page, **more):
    m = exporter.build_vr_scene_manifest_from_ordered_geometry(page, workspace_id="ws", project_id="PR", for_editable_overlay=True)
    return exporter.build_vr_editable_design_from_ordered_geometry(page, m, **more)


def heights(design):
    return {w["heightM"] for w in design["geometry"]["walls"]}


def test_the_assumed_height_is_used_only_when_there_is_no_other():
    bare = house(plan(0))
    assert heights(bare) == {2.4} and bare["orderedGeometrySummary"]["heightAuthority"] == exporter.ASSUMED_3D_WALL_HEIGHT
    read = house(plan(0, 2700))
    assert heights(read) == {2.7} and read["orderedGeometrySummary"]["heightAuthority"] == "authenticated_source_height"
    assert heights(house(plan(0), user_confirmed_wall_height_mm=3000)) == {3.0}


def test_the_reading_itself_is_left_without_a_height():
    page = plan(0)
    before = copy.deepcopy(page)
    house(page)
    assert page == before and exporter.source_wall_height_mm(page) is None


def test_only_plans_without_a_height_are_named_as_assumed():
    assert exporter.assumed_wall_height_message([plan(0, 2400)]) == ""
    one, two = exporter.assumed_wall_height_message([plan(0, 2400), plan(3)]), exporter.assumed_wall_height_message([plan(3), plan(4)])
    assert "PDF page 4," in one and "assumed 2,400 mm" in one and "PDF pages 4, 5," in two


def test_a_wall_tapped_in_3d_can_say_it_is_assumed():
    bare, read = exporter.takeoff_reference([plan(0), plan(1, 2400)])["storeys"]
    assert bare["assumedWallHeightMm"] == 2400.0 and "assumedWallHeightMm" not in read


def test_an_unedited_house_at_the_assumed_height_costs_what_the_takeoff_does():
    design = house(plan(0))
    base = {"lines": [{"rate_key": key, "trade": key, "quantity": 10.0, "unit_rate": 50.0} for key in exporter._quantities_of_a_vr_draft(design)[0]]}
    lines = exporter.recalculate_takeoff_from_vr_draft(base, design, published_vr_draft=design)["lines"]
    assert lines and {x["quantity"] for x in lines} == {10.0}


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
    assert "no walls could be placed" in st.error.call_args.args[0]


def test_a_storey_at_the_assumed_height_is_named(monkeypatch):
    st, made = press(monkeypatch, [plan(0, 2400), plan(1)], [{"proposalId": "w"}])
    made.assert_called_once()
    assert "PDF page 2," in st.warning.call_args.args[0]


def test_the_job_sent_to_jobhub_is_priced_from_the_takeoff_not_the_assumed_walls(monkeypatch, tmp_path):
    root = tmp_path / "vr_workspaces"
    monkeypatch.setattr(suite, "VR_WORKSPACES_ROOT", root)
    page = plan(0)
    manifest = exporter.build_vr_scene_manifest_from_ordered_geometry(page, workspace_id="ws", project_id="PR", for_editable_overlay=True)
    design = house(page)
    base = {"lines": [{"rate_key": key, "trade": key, "quantity": 10.0, "unit_rate": 50.0} for key in exporter._quantities_of_a_vr_draft(design)[0]]}
    suite.publish_workspace_to_local_vr("ws", manifest=manifest, design_draft=design, base_live_costing=base, workspaces_root=root)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), suite.create_vr_handler(extra_roots=(root,)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        ask = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/editor/workspaces/ws/publish-jobhub", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(ask, timeout=10) as answer:
            job = json.loads(answer.read())
    finally:
        server.shutdown()
        server.server_close()
    assert job["trades"] and {x["quantity"] for x in job["trades"]} == {10.0}


def test_a_price_made_from_the_model_alone_names_the_assumed_walls():
    def priced(design):
        return exporter.recalculate_takeoff_from_vr_draft({"lines": []}, design, published_vr_draft=design)

    bare, read = priced(house(plan(0))), priced(house(plan(0, 2700)))
    named = {x["rate_key"] for x in bare["lines"] if "walls assumed 2,400 mm high" in x["trade"]}
    assert named and named == {x["rate_key"] for x in bare["lines"]} & set(exporter.WALL_AREA_RATE_KEYS) and bare["priced_on_assumed_wall_height_mm"] == 2400.0
    assert not any("assumed" in x["trade"] for x in read["lines"]) and read["priced_on_assumed_wall_height_mm"] is None
    raised = house(plan(0))
    for wall in raised["geometry"]["walls"]:
        wall["heightM"] = 2.7
    assert not any("assumed" in x["trade"] for x in priced(raised)["lines"])
