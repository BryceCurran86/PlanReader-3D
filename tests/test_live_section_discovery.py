from types import SimpleNamespace as NS
import pytest
import pb_live_section_discovery as module
from pb_migration_contracts import EvidenceResolutionStatus as Status

RING=((0,0),(10,0),(10,10),(0,10))

def mark(**kw):
    fields=dict(document_id="doc",source_sha256="a"*64,page_id="1",viewport_id="v",revision_id="r",snapshot_id="s",
                record_id="mark",raw_text="FT1",bbox_pdf_pts=(1,1,2,2))
    fields.update(kw)
    return NS(**fields)

def discover(monkeypatch,marks,*,complete=True,status=Status.CORROBORATED,interior_holes=(),failed_pages=()):
    source=NS(published_snapshot_for_revision=lambda revision: NS(
        snapshot=NS(snapshot_id="s"),revision=NS(document_id="doc",source_sha256="a"*64),
        coverage=NS(decoded_pages=("1",),failed_pages=failed_pages))
        if revision=="r" else None)
    class Producer:
        def __init__(self): self._source=source
        @classmethod
        def from_source_visibility_producer(cls,actual):
            assert actual is source
            return cls()
        def publish(self,revision):
            assert revision=="r"
            def resolve(selector):
                assert selector.key==("doc","r","a"*64,"s","1","v")
                return NS(records=marks,status=status,scope_complete=complete)
            return NS(resolve_occurrences=resolve)
    monkeypatch.setattr(module,"SourceMaterialSemanticProducer",Producer)
    return module.discover_native_section_ownership(source=source,revision_id="r",
        snapshot_id="s",page_id="1",viewport_id="v",physical_room_id="room",parent_ring=RING,
        interior_holes=interior_holes)

def test_discover_unique_native_mark(monkeypatch):
    assert discover(monkeypatch,[mark()])=={"physical_room_id":"room","sections":(
        {"section_id":"mark","label":"FT1","label_bounds_pdf_pts":(1,1,2,2)},)}

@pytest.mark.parametrize("fields",[
    {"page_id":"2"},{"viewport_id":"other"},{"revision_id":"other"},{"snapshot_id":"other"},
    {"bbox_pdf_pts":(11,11,12,12)},{"bbox_pdf_pts":(0,0,2,2)}])
def test_foreign_or_outside_mark(monkeypatch,fields):
    assert not discover(monkeypatch,[mark(**fields)])["sections"]

def test_incomplete_scope(monkeypatch):
    assert not discover(monkeypatch,[mark()],complete=False)["sections"]

def test_duplicate_identity(monkeypatch):
    assert not discover(monkeypatch,[mark(),mark()])["sections"]


def test_discovery_excludes_marks_inside_or_crossing_parent_island(monkeypatch):
    hole=((4,4),(6,4),(6,6),(4,6))
    rows=discover(monkeypatch,[mark(),mark(record_id="inside",bbox_pdf_pts=(4.5,4.5,5.5,5.5)),
                               mark(record_id="cross",bbox_pdf_pts=(3.5,4.5,4.5,5.5))],
                  interior_holes=(hole,))
    assert [r["section_id"] for r in rows["sections"]]==["mark"]


@pytest.mark.parametrize("fields",[{"source_sha256":"b"*64},{"document_id":"other"}])
def test_foreign_material_lineage_cannot_discover_section(monkeypatch,fields):
    assert not discover(monkeypatch,[mark(**fields)])["sections"]


def test_failed_page_and_empty_blocked_scope_do_not_issue(monkeypatch):
    assert not discover(monkeypatch,[mark()],failed_pages=("1",))["sections"]
    assert not discover(monkeypatch,[],complete=False,status=Status.ABSTAINED)["sections"]
