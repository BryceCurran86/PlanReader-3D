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
            polygon_pdf_pts=RING,source_room_face_record_id="face",geometry_complete=True)
    q=NS(family="room_area",status=AuthorityStatus.FIRM.value,authority=authority,abstained=False,
         blocking_reasons=(),quantity_id="q",evidence_ids=("e",),value=20,
         unit="m2",input_entity_ids=("room",))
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


def test_connected_rcp_viewport_requires_exact_original_page_and_view(monkeypatch):
    import fitz
    import pb_cross_view_ceiling_finish_authority as authority
    import pb_viewport_segmentation as segmentation
    from pb_section_material_session import resolve_section_rcp_viewport

    with fitz.open() as document:
        document.new_page()
        payload = document.tobytes()
    source = NS(published_snapshot_for_revision=lambda revision:
                NS(coverage=NS(decoded_pages=("1",))))
    monkeypatch.setattr(authority, "_rcp_viewports", lambda *a, **k: {})
    monkeypatch.setattr(authority, "_source_bytes", lambda *a: payload)
    view = NS(view_id="v", page_number=1, view_type="reflected_ceiling_plan",
              status="resolved", bounding_box=(0, 0, 10, 10))
    found = [view]
    def segment(page, **kwargs):
        assert kwargs == dict(page_number=1, source_connected_table_cell_shadow=True,
                              source_native_multipath_semantic_frame_shadow=True,
                              source_connected_text_cell_plan_frame_shadow=True)
        return tuple(found)
    monkeypatch.setattr(segmentation, "segment_page_viewports", segment)
    monkeypatch.setattr(segmentation, "is_segment_page_viewports_product", lambda v: v in found)
    monkeypatch.setattr(segmentation, "validate_non_overlapping_viewports", lambda vs: True)
    def resolve(page="1", viewport="v"):
        return resolve_section_rcp_viewport(source, revision_id="r", page_id=page, viewport_id=viewport)
    assert resolve() == ((0., 0., 10., 10.), True)
    assert resolve("2") == (None, False)
    assert resolve(viewport="other") == (None, False)
    found.append(view)
    assert resolve() == (None, False)
    found[:] = [NS(**{**vars(view), "view_type": "floor_plan"})]
    assert resolve() == (None, False)
    # Ordinary authority must win, without calling the fallback.
    monkeypatch.setattr(authority, "_rcp_viewports", lambda *a, **k: {("1", "v"): (1, 1, 5, 5)})
    assert resolve() == ((1, 1, 5, 5), False)


def test_independent_scaled_rcp_net_parent_requires_original_scale(monkeypatch):
    from pb_physical_scale_authority import PhysicalScaleProducer
    c,r,q,_=inputs()
    c.measurement_authority=q.authority=MeasurementAuthorityType.PDF_SCALED.value
    r.geometry_complete=True
    r.area_page_pts2=96
    r.interior_hole_rings_pdf_pts=(((4,4),(6,4),(6,6),(4,6)),)
    c.area_m2=q.value=.96
    c.physical_scale_record_id="e"
    q.unit="m2"
    q.input_entity_ids=("room",)
    q.metadata=dict(page_no=1,viewport_id="v",source_sha256="a"*64,revision_id="r")
    result=[]
    def publish(selector):
        e=NS(selector=selector,record_id="e",source_kind="native_graphic_scale_bar",
             source_segment_observation_ids=("line",),source_text_observation_ids=("text",),
             mm_per_point=100)
        result.append(e)
        return NS(status=Status.CORROBORATED,evidence=e)
    monkeypatch.setattr(PhysicalScaleProducer,"from_source_visibility_producer",
                        lambda source: NS(publish_scope=publish))
    source=object()
    assert module.resolve_scaled_ceiling_metric_receipt(c,r,q,source=source)=="e"
    assert result[-1].selector.page_id=="1" and result[-1].selector.viewport_id=="v"
    # Gross rectangle includes the excluded island: not the same physical area.
    c.area_m2=q.value=1
    assert module.resolve_scaled_ceiling_metric_receipt(c,r,q,source=source) is None
    c.area_m2=q.value=.96
    q.metadata["page_no"]=2
    assert module.resolve_scaled_ceiling_metric_receipt(c,r,q,source=source) is None
    q.metadata["page_no"]=1
    q.evidence_ids=("foreign",)
    assert module.resolve_scaled_ceiling_metric_receipt(c,r,q,source=source) is None
    q.evidence_ids=("e",)
    q.metadata["scale_conflicts"]=("disputed",)
    assert module.resolve_scaled_ceiling_metric_receipt(c,r,q,source=source) is None


@pytest.mark.parametrize("unit,owners,complete", [
    ("m", ("room",), True),
    ("m2", ("other",), True),
    ("m2", ("room", "other"), True),
    ("m2", ("room",), False),
])
def test_figured_rcp_requires_exact_metric_parent(monkeypatch,unit,owners,complete):
    def change(c,r,q,record):
        q.unit=unit
        q.input_entity_ids=owners
        r.geometry_complete=complete
    assert check(monkeypatch,change) is None
