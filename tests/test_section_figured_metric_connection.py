from types import SimpleNamespace as NS
import pytest
import pb_section_figured_metric_connection as metric
from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus as Status

RING=((0,0),(10,0),(10,10),(0,10))

def inputs():
    floor=NS(metric_area_quantity_id="q",polygon_pdf_pts=RING,
        source_room_face_record_id="face",snapshot_id="snap",
        document_id="doc",page_id="1",viewport_id="view",revision_id="rev",
        source_sha256="a"*64)
    room=NS(polygon_pdf_pts=RING,source_room_face_record_id="face",
        physical_room_id="room",interior_hole_rings_pdf_pts=())
    quantity=NS(quantity_id="q",authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
        abstained=False,blocking_reasons=(),evidence_ids=("e",),value=20)
    meta=dict(source_dimension_snapshot_id="snap",room_snapshot_id="snap",
        room_revision_id="rev",source_sha256="a"*64,
        source_dimension_box_pdf_pts=[0,0,10,10],
        horizontal_value_mm=4000,vertical_value_mm=5000)
    atom=NS(status=Status.CORROBORATED,evidence_id="e",document_id="doc",
        page_id="1",viewport_id="view",normalized_value=20,metadata=meta)
    record=NS(area_evidence=atom,physical_room_id="room",
        source_room_face_record_id="face",source_dimension_page_id="1")
    return floor,room,quantity,record

def resolve(monkeypatch, modify=lambda *args:None):
    floor,room,q,record=inputs()
    modify(floor,room,q,record)
    monkeypatch.setattr(metric,"get_authenticated_room_area_record",
        lambda snapshot,evidence: record if snapshot=="snap" and evidence=="e" else None)
    return metric.resolve_figured_section_metric_receipt(floor=floor,room=room,quantity=q)

def test_exact_registered_same_page_rectangle(monkeypatch):
    assert resolve(monkeypatch)=="e"

@pytest.mark.parametrize("key,value",[
    ("source_dimension_snapshot_id","other"),
    ("room_revision_id","other"),
    ("source_dimension_box_pdf_pts",[0,0,10,11]),
    ("horizontal_value_mm",5000),
    ("vertical_value_mm",float("nan")),
    ("horizontal_value_mm",True),
])
def test_reject_wrong_original_dimension_plane(monkeypatch,key,value):
    assert resolve(monkeypatch,lambda f,r,q,a:a.area_evidence.metadata.update({key:value})) is None

def test_cross_sheet_rejected(monkeypatch):
    assert resolve(monkeypatch,lambda f,r,q,a:setattr(a,"source_dimension_page_id","2")) is None

def test_receipt_absent(monkeypatch):
    assert resolve(monkeypatch,lambda f,r,q,a:setattr(q,"evidence_ids",("missing",))) is None

def test_parent_exclusion_rejected(monkeypatch):
    assert resolve(monkeypatch,lambda f,r,q,a:setattr(r,"interior_hole_rings_pdf_pts",(RING,))) is None

def test_unregistered_duplicate_receipt_rejected(monkeypatch):
    assert resolve(monkeypatch,lambda f,r,q,a:setattr(q,"evidence_ids",("e","e"))) is None


def test_same_view_producer_receipt_consumed(monkeypatch):
    from pb_same_view_room_area_authority import (
        SameViewRoomAreaRecord, SameViewRoomAreaResult, _RECORD_SEAL,
    )
    floor,room,q,old=inputs()
    record=SameViewRoomAreaRecord(physical_room_id=room.physical_room_id,
        source_room_face_record_id=room.source_room_face_record_id,
        room_label="Room",source_dimension_page_id="1",
        source_label_observation_ids=("label",),source_label_receipt_ids=("label-receipt",),
        horizontal_dimension_id="dim1",vertical_dimension_id="dim2",
        area_evidence=old.area_evidence,_seal=_RECORD_SEAL)
    result=SameViewRoomAreaResult(status=Status.CORROBORATED,reason_codes=(),
        records=(record,),unresolved_physical_room_ids=())
    monkeypatch.setattr(metric,"get_authenticated_room_area_record",lambda *a:None)
    assert metric.resolve_figured_section_metric_receipt(
        floor=floor,room=room,quantity=q,runtime_results=(result,))=="e"
    assert metric.resolve_figured_section_metric_receipt(
        floor=floor,room=room,quantity=q,runtime_results=(result,result)) is None
    assert metric.resolve_figured_section_metric_receipt(
        floor=floor,room=room,quantity=q,runtime_results=()) is None
