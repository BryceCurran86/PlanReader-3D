from types import SimpleNamespace
from dataclasses import replace
import pytest

from pb_live_section_floor_connection import _require_section_trace_scope
from pb_quantity_takeoff_adapter import CommercialTakeoffSourceTrace
from pb_source_closed_run_export import SourceClosedRunConflictError


def fixture(viewport="v"):
    floor = SimpleNamespace(document_id="doc", source_sha256="a"*64,
                            revision_id="rev", page_id="1", viewport_id=viewport)
    trace = CommercialTakeoffSourceTrace(
        workspace_id=1, project_id="project", document_id="doc",
        source_sha256="a"*64, source_page="1", viewport_id="v",
        revision_id="rev", current_revision_id="rev",
        evidence_ids=("metric",), canonical_entity_ids=("floor",),
        source_bbox=(0,0,10,10))
    return floor, trace


@pytest.mark.parametrize("viewport", ["v", None])
def test_exact_metric_viewport_accepted(viewport):
    floor, trace = fixture(viewport)
    _require_section_trace_scope(trace, floor, "v")


@pytest.mark.parametrize("field,value", [
    ("viewport_id", "other"), ("document_id", "other"),
    ("source_sha256", "b"*64), ("source_page", "2"),
])
def test_same_area_foreign_trace_rejected(field, value):
    floor, trace = fixture()
    with pytest.raises(SourceClosedRunConflictError, match="metric scope mismatch"):
        _require_section_trace_scope(replace(trace, **{field:value}), floor, "v")

def test_foreign_current_revision_rejected_by_independent_metric_owner():
    floor, trace = fixture()
    foreign = replace(trace, revision_id="other", current_revision_id="other")
    with pytest.raises(SourceClosedRunConflictError, match="metric scope mismatch"):
        _require_section_trace_scope(foreign, floor, "v")


@pytest.mark.parametrize("field", ["revision_id", "current_revision_id"])
def test_stale_trace_rejected_by_existing_constructor(field):
    from pb_quantity_takeoff_adapter import MissingCommercialAuthorityError

    _, trace = fixture()
    with pytest.raises(MissingCommercialAuthorityError, match="revision_id is stale"):
        replace(trace, **{field: "other"})



@pytest.mark.parametrize("metric_viewport", [None, "", " v", "other"])
def test_missing_or_conflicting_metric_owner_rejected(metric_viewport):
    floor, trace = fixture()
    with pytest.raises(SourceClosedRunConflictError, match="metric scope mismatch"):
        _require_section_trace_scope(trace, floor, metric_viewport)


def test_source_owned_floor_finish_viewport_fallback_is_exact(monkeypatch):
    import pb_cross_view_floor_finish_authority as authority
    import pb_viewport_segmentation as segmentation
    from pb_section_material_session import resolve_section_floor_viewport

    source = SimpleNamespace(published_snapshot_for_revision=lambda revision:
        SimpleNamespace(coverage=SimpleNamespace(decoded_pages=("1",))))
    monkeypatch.setattr(authority, "_floor_finish_viewports", lambda *a, **k: {})
    view = SimpleNamespace(view_id="v", page_number=1, view_type="floor_finish_plan",
        status="resolved", bounding_box=(0, 0, 10, 10),
        provenance={"source_owned_plan_view_proven": True})
    found = [view]
    def segment(actual, **kwargs):
        assert actual is source
        assert kwargs == dict(revision_id="r", page_id="1", physical_plan_view_shadow=True)
        return tuple(found)
    monkeypatch.setattr(segmentation, "segment_source_page_viewports", segment)
    monkeypatch.setattr(segmentation, "is_segment_page_viewports_product", lambda v: v in found)
    monkeypatch.setattr(segmentation, "validate_non_overlapping_viewports", lambda vs: True)
    def resolve(page="1", viewport="v"):
        return resolve_section_floor_viewport(source, revision_id="r", page_id=page, viewport_id=viewport)
    assert resolve() == ((0., 0., 10., 10.), True)
    assert resolve("2") == (None, False)
    assert resolve(viewport="other") == (None, False)
    found.append(view)
    assert resolve() == (None, False)
    found[:] = [SimpleNamespace(**{**vars(view), "view_type": "floor_plan"})]
    assert resolve() == (None, False)
    found[:] = [SimpleNamespace(**{**vars(view), "provenance": {}})]
    assert resolve() == (None, False)
    monkeypatch.setattr(authority, "_floor_finish_viewports", lambda *a, **k: {("1", "v"): (1, 1, 5, 5)})
    assert resolve() == ((1, 1, 5, 5), False)
