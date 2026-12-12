from types import SimpleNamespace as N
from dataclasses import dataclass
import pytest
from pb_vr_issue_replay import registration,mark_native,diagnose,review_packet
from pb_user_assisted_review_topology import read_review_packet
from pb_native_page_frame import NativePageFrame

SHA="a"*64
def fixture(shift=(0,0)):
    paths=[(1,), (2,), (3,)]
    lines=[((0.,0.),(4.,0.)),((4.,0.),(4.,3.)),((4.,3.),(0.,3.))]
    objects=[];walls=[]
    for i,(a,b) in enumerate(lines):
        objects.append(dict(objectType="wall",levelId="level-1",source=dict(page=2,originalGeometryRef=f"source-native-plan:p2:internal:w{i}:paths[{i+1}]"),geometry=dict(start=a,end=b)))
        walls.append(N(native_path_ids=paths[i],start_m=tuple(x+y for x,y in zip(a,shift)),end_m=tuple(x+y for x,y in zip(b,shift))))
    manifest=dict(scope=dict(sourceSha256=SHA),coordinateSystem=dict(renderOrigin=[0,0,0],sourceToModelTransform=None),objects=objects)
    x=N(source_sha256=SHA,scale_authority="printed_text",m_per_pt=.035,level_id="level-1",page_index=1,origin_pdf_pts=(10,10),walls=walls,openings=[])
    return manifest,x
def test_registration_requires_nonparallel_native_witnesses_and_consistent_translation():
    m,x=fixture((.2,.3));r=registration(m,x)
    assert r["witnessCount"]==3 and r["translationM"]==pytest.approx([.2,.3])
    frame=NativePageFrame(0,600,600,600,600)
    assert mark_native([0,0],r,frame)==pytest.approx([10+.2/.035,10+.3/.035])
    packet=review_packet(r,frame,[dict(correction_id="f",category="reject_candidate",kind="line",native_points_pdf_pts=[[15,20],[15,30]],authority="user_selected_geometry")])
    assert read_review_packet(packet,source_sha256=SHA,page_index=1,coordinate_frame=frame.__dict__).marks[0].role=="user_reject"
    x.walls[-1].start_m=(9,3)
    with pytest.raises(ValueError):registration(m,x)
def test_unknown_opening_does_not_create_fabricated_chord():
    m,x=fixture();r=registration(m,x);frame=NativePageFrame(0,600,600,600,600)
    design={"geometry":{"walls":[]}}
    flag=dict(id="f",levelId="level-1",kind="opening",issueType="missing",center=[1,0,1],radiusM=.2,mark=dict(kind="plan-point",points=[[1,0,1]]))
    report,corr=diagnose(flag,design,design,x,r,frame)
    assert corr is None and report["commercialAuthority"] is False and report["autoApplied"] is False
    assert "source candidates 0" in report["reason"]
