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
    ("source_sha256", "b"*64), ("revision_id", "other"),
    ("current_revision_id", "other"), ("source_page", "2"),
])
def test_same_area_foreign_trace_rejected(field, value):
    floor, trace = fixture()
    with pytest.raises(SourceClosedRunConflictError, match="metric scope mismatch"):
        _require_section_trace_scope(replace(trace, **{field:value}), floor, "v")


@pytest.mark.parametrize("metric_viewport", [None, "", " v", "other"])
def test_missing_or_conflicting_metric_owner_rejected(metric_viewport):
    floor, trace = fixture()
    with pytest.raises(SourceClosedRunConflictError, match="metric scope mismatch"):
        _require_section_trace_scope(trace, floor, metric_viewport)
