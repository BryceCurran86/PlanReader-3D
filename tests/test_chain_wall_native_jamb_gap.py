"""Native interrupted wall face references, without granting tracer/finish authority."""
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest
from pb_chain_room_wall_face_shadow import measure_wall_faces
from pb_chain_wall_native_jamb_gap import recover_closed_ring_native_gaps
from pb_migration_contracts import EvidenceResolutionStatus as S

SHA="a"*64

def stroke(a,b,w=1.0):
    return dict(type="s",fill=None,color=(0.,0.,0.),stroke_opacity=1.,width=w,dashes="[] 0",items=(("l",a,b),))

def model(vertical=False):
    # Native thick wall faces interrupted between two jambs on two rails;
    # the drafting threshold lines are thinner and continue across the gap.
    lines=[stroke((0,100),(30,100)),stroke((70,100),(100,100)),
           stroke((0,105),(30,105)),stroke((70,105),(100,105)),
           stroke((30,100),(30,105)),stroke((70,100),(70,105)),
           stroke((30,100),(70,100),.5),stroke((30,105),(70,105),.5)]
    bbox=(0,0,100,99.5); tag=(47,98,53,107)
    if vertical:
        lines=[stroke(a[::-1],b[::-1],r["width"]) for r in lines for _,a,b in r["items"]]
        bbox=(0,0,99.5,100);tag=(98,47,107,53)
    room=NS(record_id="rm",room_name="ROOM",general_ring_bbox=bbox,status=S.CANDIDATE,
            width_mm=2000.,depth_mm=2000.,outline_area_m2=4.,rectangle_area_m2=4.)
    ring=NS(record_id="ring",ring_record_id="native-ring",ring_bbox_pdf_pts=bbox,
            room_names=("ROOM",),status=S.CANDIDATE,bounding_closure_ids=())
    schedule=NS(type_mark="D01",width_mm=800,height_mm=2000,dimension_basis="leaf",page_no=2)
    return lines,room,ring,tag,schedule

def bind(lines,ring,tag,schedule,**kwargs):
    x0,y0,x1,y1=ring.ring_bbox_pdf_pts
    polygon=kwargs.get("polygon",((x0,y0),(x1,y0),(x1,y1),(x0,y1)))
    return recover_closed_ring_native_gaps(lines,kwargs.get("tags",[("D01",tag)]),[ring],
        kwargs.get("schedule_rows",[schedule]),(),source_sha256=SHA,page_index=0,
        mm_per_point=kwargs.get("ratio",20.),ring_polygons={ring.record_id:polygon})

@pytest.mark.parametrize("vertical",[False,True])
def test_source_native_jambs_recover_closed_ring_without_tracer_changes(vertical):
    lines,room,ring,tag,schedule=model(vertical)
    doors=bind(lines,ring,tag,schedule)
    assert len(doors)==1 and doors[0].gap_mm==800.
    assert doors[0].native_gap_proof["source_sha256"]==SHA
    assert doors[0].native_gap_proof["native_wall_face_path_indices"]==(0,1,2,3)
    assert doors[0].native_gap_proof["native_jamb_path_indices"]==(4,5)
    face,=measure_wall_faces([room],[ring],doors,{"rm":2400.},
        source_sha256=SHA,opening_tags=[("D01",tag)])
    assert face.status is S.CANDIDATE and face.gross_area_m2==19.2
    assert face.net_area_m2==17.6 and face.deduction_m2==1.6
    assert face.diagnostic_only and not face.commercial_projection_allowed
    foreign,=measure_wall_faces([room],[ring],doors,{"rm":2400.},
        source_sha256="b"*64,opening_tags=[("D01",tag)])
    assert foreign.status is S.ABSTAINED
    modified=replace(doors[0],width_mm=900.)
    altered,=measure_wall_faces([room],[ring],[modified],{"rm":2400.},
        source_sha256=SHA,opening_tags=[("D01",tag)])
    assert altered.status is S.ABSTAINED

@pytest.mark.parametrize("defect",["missing_jamb","solid_face","incorrect_width","missing_scale",
                                  "duplicate_schedule","foreign_tag","unknown_basis","competing_tag","nonrectangular_ring"])
def test_without_complete_independent_source_evidence_abstain(defect):
    lines,room,ring,tag,schedule=model()
    kwargs={}
    if defect=="missing_jamb": lines.pop(4)
    elif defect=="solid_face": lines.append(stroke((30,100),(70,100)))
    elif defect=="incorrect_width": kwargs["ratio"]=25.
    elif defect=="missing_scale": kwargs["ratio"]=None
    elif defect=="duplicate_schedule": kwargs["schedule_rows"]=[schedule,schedule]
    elif defect=="foreign_tag": tag=(47,130,53,139)
    elif defect=="nonrectangular_ring": kwargs["polygon"]=((0,0),(100,0),(100,20),(30,20),(30,99.5),(0,99.5))
    elif defect=="unknown_basis": schedule.dimension_basis=""
    elif defect=="competing_tag":
        kwargs["tags"]=[("D01",tag),("D02",tag)]
        kwargs["schedule_rows"]=[schedule,NS(**{**vars(schedule),"type_mark":"D02"})]
    assert not bind(lines,ring,tag,schedule,**kwargs)


def test_original_maryborough_closed_ring_door_seals_gross_and_net_reference():
    """Held-out original source, not a project-specific measuring rule."""
    import hashlib
    import os
    from pathlib import Path
    import fitz
    from pb_chain_room_publication import project_scoped_registered_chain_ceilings
    from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages
    path=Path(os.environ.get("PLANREADER_MARYBOROUGH_ORIGINAL_PDF",
                            "documents/sources/Arch_Combined_Maryborough_Service_Station.pdf"))
    if not path.is_file():
        if "PLANREADER_MARYBOROUGH_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    sha=hashlib.sha256(payload).hexdigest()
    assert sha=="b1be53531412005f42937c89d0cfce66fbbe608315016bbb56731029ffc9e007"
    with fitz.open(stream=payload,filetype="pdf") as doc:
        selected=tuple(range(len(doc)))
        scope=classify_source_floor_plan_pages(doc,selected)
    refs=[]
    project_scoped_registered_chain_ceilings(path,source_sha256=sha,source_scope=scope,
        selected_page_indices=selected,project_id="customer-workspace:1",workspace_id=1,
        existing_rows=(),wall_review_sink=refs)
    assert len(refs)==14
    assert all(r["inclusion_status"]=="EXCLUSION" and r["row_role"]=="reference_only" for r in refs)
    room={r["quantity_family"]:r for r in refs if r["location"]=="COLD ROOM"}
    assert room["wall_gross_area"]["quantity"]==49.8
    assert room["wall_net_area"]["quantity"]==48.2
    meta=room["wall_net_area"]["commercial_projection_provenance"]["quantity"]["metadata"]
    door,=meta["doors"]
    assert door["mark"]=="D16" and door["width_mm"]==800. and door["height_mm"]==2000.
    assert door["record_id"] in room["wall_net_area"]["evidence_ids"]
    proof=door["source_native_jamb_gap"]
    assert proof["source_sha256"]==sha and proof["source_page"]=="7" and proof["schedule_page"]=="28"
