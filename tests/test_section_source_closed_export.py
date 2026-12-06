from dataclasses import replace

import pytest

import pb_section_source_closed_export as export
from pb_quantity_takeoff_adapter import CommercialTakeoffSourceTrace
from pb_source_closed_run_export import SourceClosedRunConflictError
from test_commercial_section_quantity import binding, parent, rect


def trace(p):
    return CommercialTakeoffSourceTrace(
        workspace_id=1,project_id="test",document_id="doc",
        source_sha256=p.metadata["source_sha256"],source_page="1",
        viewport_id="v",revision_id="rev",current_revision_id="rev",
        evidence_ids=p.evidence_ids,canonical_entity_ids=p.input_entity_ids,
        source_bbox=(0,0,10,10))


def seal(monkeypatch, bindings=(), p=None, existing=(), parent_trace=None, ring=None):
    p=p or parent()
    monkeypatch.setattr(export,"authenticate_section_finish_bindings",lambda **kw:bindings)
    return export.seal_authenticated_section_finishes(
        source=None,parent=p,parent_trace=parent_trace or trace(p),
        parent_ring=ring or rect(0,0,10,10),ownership={},
        parent_metric_receipt_id="metric",existing_finish_quantities=existing)


def test_independent_sections_seal_with_exact_trace(monkeypatch):
    rows,traces,sealed,remainder=seal(monkeypatch,
        (binding(),binding("b",(4,0,10,10))))
    assert len(rows)==len(traces)==len(sealed.quantities)==2
    assert remainder==0
    assert all(q.lineage_ok for q in sealed.quantities)
    assert sorted(q.value for q in sealed.quantities)==[8,12]
    assert traces[rows[0].quantity_id].source_bbox==(0,0,4,10)


def test_independent_ceiling_seals(monkeypatch):
    rows,_,sealed,remainder=seal(monkeypatch,
        (binding(family="ceiling_lining"),),p=parent("ceiling_area"))
    assert rows[0].family=="ceiling_lining"
    assert sealed.quantities[0].lineage_ok
    assert remainder==12


def test_existing_full_parent_finish_is_not_replaced(monkeypatch):
    existing=replace(parent(),family="floor_finish_area")
    with pytest.raises(SourceClosedRunConflictError,match="existing finish owner"):
        seal(monkeypatch,(binding(),),existing=(existing,))


def test_existing_mark_is_not_reused(monkeypatch):
    existing=replace(parent(),family="floor_finish_area",
        input_entity_ids=("other",),metadata={"finish_occurrence_record_id":"occ-a"})
    with pytest.raises(SourceClosedRunConflictError,match="existing material occurrence"):
        seal(monkeypatch,(binding(),),existing=(existing,))


def test_bad_parent_trace_rejected(monkeypatch):
    with pytest.raises(SourceClosedRunConflictError):
        seal(monkeypatch,(binding(),),parent_trace=replace(trace(parent()),source_sha256="b"*64))


def test_out_of_scope_parent_rejected(monkeypatch):
    with pytest.raises(SourceClosedRunConflictError,match="bounds mismatch"):
        seal(monkeypatch,(binding(),),ring=rect(0,0,11,10))


def test_no_explicit_boundary_emits_no_section(monkeypatch):
    rows,traces,sealed,remainder=seal(monkeypatch)
    assert not rows and not traces and not sealed.quantities
    assert remainder==20
