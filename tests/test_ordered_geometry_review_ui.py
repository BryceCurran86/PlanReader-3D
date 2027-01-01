from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
import ast

import fitz
import pytest

import pb_ordered_geometry_review_ui as ui


def original(tmp_path):
    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.new_page()
        doc.save(path)
    return path


def candidate(source, *, status="CANDIDATE"):
    digest = source.digest
    row = dict(status=status, source_sha256=digest, page_index=1,
               quantity_authorized=False, commercial_publishable=False,
               openings=[], regions=[], unbound_labels=[],
               pipeline_receipt=dict(controller=ui.CONTROLLER_VERSION,
                   source_sha256=digest, page_index=1,
                   completed_review_stages=list(ui.REVIEW_STAGES) if status=="CANDIDATE" else [],
                   accepted_candidate=status=="CANDIDATE"))
    return dict(controller=ui.CONTROLLER_VERSION, source_sha256=digest,
                quantity_authorized=False, commercial_publishable=False, pages=[row],
                page_selection=[dict(page_index=0,classification="not_floor_plan",source_route=None),
                                dict(page_index=1,classification="floor_plan",source_route="native_vector")])


def source_for(path, workspace=1, document=2):
    return ui.registered_review_source(path, workspace_id=workspace, document_id=document,
                                       registered_sha=sha256(path.read_bytes()).hexdigest())


def test_session_deduplicates_document_runs_and_overlays(tmp_path, monkeypatch):
    path = original(tmp_path)
    source = source_for(path)
    session = {}
    producer = Mock(return_value=candidate(source))
    renderer = Mock(return_value=b"overlay")
    monkeypatch.setattr(ui,"run_ordered_geometry",producer)
    monkeypatch.setattr(ui,"render_fixed_regions",renderer)
    assert ui.ordered_review_report(session,source) is None
    producer.assert_not_called()
    report = ui.ordered_review_report(session,source,launch=True)
    assert producer.call_count == 1
    assert producer.call_args.kwargs["expected_source_sha256"] == source.digest
    # User changes page and clicks Run again: the same document is reused.
    second = ui.ordered_review_report(session,source,launch=True)
    assert second == report and producer.call_count == 1
    second["pages"][0]["openings"].append({"tamper":True})
    assert ui.ordered_review_report(session,source)==report
    assert ui.ordered_review_overlay(session,source,report,1)==b"overlay"
    assert ui.ordered_review_overlay(session,source,report,1)==b"overlay"
    assert renderer.call_count == 1
    with pytest.raises(ValueError,match="No accepted"):
        ui.ordered_review_overlay(session,source,report,0)
    # Refresh is an explicit request and invalidates the selected source cache.
    ui.ordered_review_report(session,source,launch=True,refresh=True)
    assert producer.call_count==2
    ui.ordered_review_overlay(session,source,report,1)
    assert renderer.call_count==2


@pytest.mark.parametrize("old_revision", [None, "2", "3", "4"])
def test_pre_fix_session_cache_is_not_reused(tmp_path, monkeypatch, old_revision):
    import json

    source = source_for(original(tmp_path))
    session = {}
    monkeypatch.setattr(ui, "usual_heights", lambda: {})
    monkeypatch.setattr(ui, "entered_wall_heights", lambda *_: {})
    monkeypatch.setattr(ui, "entered_opening_heights", lambda *_: {})
    old_key = ui.GeometryCacheKey(
        source.digest, 0,
        f"workspace:1:document:2:{ui.CONTROLLER_VERSION}",
        (f"local-review-{ui.CONTROLLER_VERSION}-pymupdf-{fitz.VersionBind}" if old_revision is None else
         f"local-review-{ui.CONTROLLER_VERSION}-cache-v{old_revision}-pymupdf-{fitz.VersionBind}"),
        "ordered-document-review",
    )
    ui._session_cache(session).put(old_key, json.dumps(candidate(source)).encode())
    producer = Mock(return_value=candidate(source))
    monkeypatch.setattr(ui, "run_ordered_geometry", producer)
    assert ui.ordered_review_report(session, source) is None
    ui.ordered_review_report(session, source, launch=True)
    producer.assert_called_once()


def test_cache_is_scoped_and_rejects_stale_original(tmp_path,monkeypatch):
    path=original(tmp_path)
    source=source_for(path)
    session={}
    producer=Mock(return_value=candidate(source))
    monkeypatch.setattr(ui,"run_ordered_geometry",producer)
    ui.ordered_review_report(session,source,launch=True)
    assert ui.ordered_review_report({},source) is None
    assert ui.ordered_review_report(session,source_for(path,workspace=9)) is None
    assert ui.ordered_review_report(session,source_for(path,document=9)) is None
    path.write_bytes(b"changed")
    with pytest.raises(ValueError,match="changed"):
        ui.ordered_review_report(session,source)
    with pytest.raises(ValueError,match="registration"):
        ui.registered_review_source(path,workspace_id=1,document_id=2,registered_sha=source.digest)
    assert producer.call_count==1


def test_abstention_is_cached_without_fallback_and_bad_report_not_cached(tmp_path,monkeypatch):
    source=source_for(original(tmp_path))
    session={}
    producer=Mock(return_value=candidate(source,status="ABSTAINED"))
    monkeypatch.setattr(ui,"run_ordered_geometry",producer)
    report=ui.ordered_review_report(session,source,launch=True)
    assert report["pages"][0]["status"]=="ABSTAINED"
    assert ui.ordered_review_report(session,source,launch=True)==report
    assert producer.call_count==1
    producer.return_value=dict(candidate(source),quantity_authorized=True)
    with pytest.raises(ValueError,match="authority"):
        ui.ordered_review_report(session,source,launch=True,refresh=True)
    assert ui.ordered_review_report(session,source) is None


def test_scale_conflict_is_explained_in_the_app(tmp_path, monkeypatch):
    source = source_for(original(tmp_path))
    report = candidate(source, status="ABSTAINED")
    report["pages"][0]["reason"] = "outlined_vector_scale_conflicting_dimension_chains"
    monkeypatch.setattr(ui, "registered_review_source", lambda *a, **k: source)
    monkeypatch.setattr(ui, "render_usual_heights", lambda *a, **k: None)
    monkeypatch.setattr(ui, "ordered_review_report", lambda *a, **k: report)
    st = SimpleNamespace(session_state={}, caption=Mock(), button=Mock(return_value=False), dataframe=Mock(),
                         write=Mock(), warning=Mock(), info=Mock(), error=Mock())
    ui.render_ordered_geometry_review(st, path=source.path, workspace_id=1, document_id=2,
                                      registered_sha=source.digest, selected_page_index=1)
    st.error.assert_not_called()
    assert any("conflicting scales" in str(call.args[0]) for call in st.warning.call_args_list)


def test_cached_report_rejects_duplicate_nested_json_keys(tmp_path, monkeypatch):
    source = source_for(original(tmp_path))
    cache = Mock()
    cache.get.return_value = b'{"pages":[{"status":"CANDIDATE","status":"ABSTAINED"}]}'
    monkeypatch.setattr(ui, "_session_cache", lambda _: cache)
    with pytest.raises(ValueError, match="duplicate JSON key: status"):
        ui.ordered_review_report({}, source)


@pytest.mark.parametrize("mode", [ui.ORDERED_REVIEW, ui.EXISTING_TOOLS, "invalid"])
def test_mapper_routes_are_exclusive(monkeypatch,tmp_path,mode):
    """Execute actual app dispatcher without starting Streamlit or database."""
    filename=Path(__file__).resolve().parents[1]/"pb_planreader_3d_app.py"
    tree=ast.parse(filename.read_text())
    fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="plan_mapper_page")
    node=ast.Module(body=[fn],type_ignores=[])
    page=dict(id=7,document_id=2,page_no=1,page_label="Elevation",page_type="Elevation",workspace_id=1)
    row=SimpleNamespace(**page)
    pages=SimpleNamespace(empty=False,itertuples=lambda:[row],
                          iloc=[SimpleNamespace(to_dict=lambda:page)])
    select=Mock(side_effect=lambda label,options,**k:options[k.get("index",0)])
    st=SimpleNamespace(session_state={},selectbox=select,
                       radio=Mock(return_value=mode),info=Mock(),caption=Mock(),error=Mock())
    ordered=Mock()
    legacy=Mock(side_effect=AssertionError("legacy mapper entered from ordered review"))
    import pb_memory_stability_v1220 as memory
    legacy_entry=Mock(side_effect=RuntimeError("explicit legacy entry"))
    monkeypatch.setattr(memory,"regular_file",legacy_entry)
    monkeypatch.setattr(ui,"render_ordered_geometry_review",ordered)
    env=dict(st=st, hero=lambda _:None, ldf=lambda *a:pages,
             lquery=lambda sql,args:[dict(path=str(tmp_path/"source.pdf"),sha256="registered")],
             ensure_mapper_page_image=legacy, Any=object, Path=Path)
    exec(compile(node,str(filename),"exec"),env)
    if mode==ui.EXISTING_TOOLS:
        with pytest.raises(RuntimeError,match="explicit legacy entry"):
            env["plan_mapper_page"]({"id":1})
        ordered.assert_not_called()
        legacy_entry.assert_called_once()
    else:
        env["plan_mapper_page"]({"id":1})
        legacy_entry.assert_not_called()
        if mode==ui.ORDERED_REVIEW:
            ordered.assert_called_once()
            assert ordered.call_args.kwargs["selected_page_index"]==0
            assert ordered.call_args.kwargs["workspace_id"]==1
        else:
            ordered.assert_not_called()
            st.error.assert_called_once()
    assert st.radio.call_args.kwargs["index"]==0
    legacy.assert_not_called()


def test_whole_ordered_run_shares_existing_raw_inventory_scope(tmp_path,monkeypatch):
    import pb_geometry_fixed_wall_pipeline as fixed
    import pb_source_floor_plan_page_scope as scope
    import pb_shared_native_vector_inventory as inv
    path=original(tmp_path)
    seen=[]
    def classify(*a,**k):
        seen.append(inv._RUN_INVENTORY.get())
        return SimpleNamespace(decisions=[
            SimpleNamespace(page_index=i,classification=scope.NOT_FLOOR_PLAN,is_mixed_sheet=False)
            for i in range(2)])
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",classify)
    assert inv._RUN_INVENTORY.get() is None
    result=fixed.run_ordered_geometry(path)
    assert not result["pages"]
    assert len(seen)==1 and seen[0] is not None
    assert inv._RUN_INVENTORY.get() is None


def test_windows_at_the_standard_height_can_still_be_given_their_own(tmp_path, monkeypatch):
    source = source_for(original(tmp_path))
    report = candidate(source, status="ABSTAINED")
    report["pages"][0]["residential_review"] = {"unified_nine_trade_takeoff": {"openings": [
        {"opening_id": "w", "opening_category": "window", "opening_height_mm": 1500.0, "opening_area_m2": 2.7, "height_evidence": {"height_source": "standard_window_height"}}]}}
    monkeypatch.setattr(ui, "registered_review_source", lambda *a, **k: source)
    monkeypatch.setattr(ui, "render_usual_heights", lambda *a, **k: None)
    monkeypatch.setattr(ui, "ordered_review_report", lambda *a, **k: report)
    asked = []
    st = SimpleNamespace(session_state={}, caption=Mock(), button=Mock(side_effect=lambda label, **k: label == "Use these heights"), dataframe=Mock(),
                         write=Mock(), warning=Mock(), info=Mock(), error=Mock(), spinner=MagicMock(), rerun=Mock(),
                         number_input=lambda label, value=0.0, **k: asked.append(label) or (1800.0 if "windows" in label else value))
    ui.render_ordered_geometry_review(st, path=source.path, workspace_id=1, document_id=2, registered_sha=source.digest, selected_page_index=1)
    st.error.assert_not_called()
    assert any("1 window has no height on the plans and is taken at the standard 1,500 mm" in str(c.args[0]) for c in st.info.call_args_list)
    assert [a for a in asked if "windows" in a] and ui.entered_opening_heights(st.session_state, source) == {"window": 1800.0}
