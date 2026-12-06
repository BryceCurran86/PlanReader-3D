from types import SimpleNamespace as NS
import pytest
import pb_live_section_ceiling_connection as module
from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus as Status

RING=((0,0),(10,0),(10,10),(0,10))

def inputs():
    authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
    c=NS(room_area_quantity_id="q",geometry_complete=True,metric_geometry_complete=True,
         metric_area_complete=True,measurement_authority=authority,coordinate_space="source_page_points",
         room_entity_id="room",source_page=1,viewport_id="v",snapshot_id="s",document_id="d",
         revision_id="r",source_sha256="a"*64,polygon_pdf_pts=RING,evidence_ids=("e",),area_m2=20)
    room=NS(canonical_room_id="room",physical_room_id="physical",page_id="1",viewport_id="v",
            snapshot_id="s",document_id="d",revision_id="r",source_sha256="a"*64,
            polygon_pdf_pts=RING,source_room_face_record_id="face")
    q=NS(family="room_area",status=AuthorityStatus.FIRM.value,authority=authority,abstained=False,
         blocking_reasons=(),quantity_id="q",evidence_ids=("e",),value=20)
    atom=NS(status=Status.CORROBORATED,evidence_id="e",document_id="d",page_id="1",
            viewport_id="v",normalized_value=20,metadata=dict(source_dimension_snapshot_id="s",
            room_snapshot_id="s",room_revision_id="r",source_sha256="a"*64,
            source_dimension_box_pdf_pts=(0,0,10,10),horizontal_value_mm=4000,vertical_value_mm=5000))
    record=NS(area_evidence=atom,physical_room_id="physical",source_room_face_record_id="face",
              source_dimension_page_id="1")
    return c,room,q,record

def check(monkeypatch,change=lambda *a:None):
    c,r,q,record=inputs()
    change(c,r,q,record)
    monkeypatch.setattr(module,"get_authenticated_room_area_record",
                        lambda snapshot,eid: record if (snapshot,eid)==("s","e") else None)
    return module.resolve_ceiling_metric_receipt(c,r,q)

def test_exact_independent_plane(monkeypatch):
    assert check(monkeypatch)=="e"

@pytest.mark.parametrize("field,value",[
    ("source_page",2),("viewport_id","other"),("snapshot_id","other"),
    ("metric_geometry_complete",False),("area_m2",21),("evidence_ids",()),
    ("polygon_pdf_pts",((0,0),(5,0),(5,10),(0,10)))])
def test_conflicting_ceiling_plane_rejected(monkeypatch,field,value):
    assert check(monkeypatch,lambda c,r,q,a:setattr(c,field,value)) is None

def test_floor_plane_receipt_not_ceiling_plane(monkeypatch):
    assert check(monkeypatch,lambda c,r,q,a:setattr(a,"source_dimension_page_id","2")) is None

def test_invalid_dimension(monkeypatch):
    assert check(monkeypatch,lambda c,r,q,a:a.area_evidence.metadata.update(horizontal_value_mm=True)) is None

def test_duplicate_receipt(monkeypatch):
    assert check(monkeypatch,lambda c,r,q,a:setattr(q,"evidence_ids",("e","e"))) is None
