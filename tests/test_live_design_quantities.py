from types import SimpleNamespace as S
from pb_live_design_quantities import design_quantities,design_cost
import pytest


def room(x,profile='flat'):
    return S(polygon_m=((x,0),(x+2,0),(x+2,2),(x,2)),interior_holes_m=(),space_class='internal',ceiling_profile=profile)


def test_union_and_live_cost_after_geometry_change():
    g=S(rooms=[room(0),room(1,'raked')],walls=[S(start_m=(0,0),end_m=(2,0)),S(start_m=(1,0),end_m=(3,0))])
    q=design_quantities(g)
    assert q['floor_m2']==6 and q['flat_ceiling_m2']==4 and q['wall_centreline_m']==3
    assert q['unresolved_ceiling_rooms']==1 and not q['measurement_authorized']
    rates={'floor_m2':20,'flat_ceiling_m2':10,'wall_centreline_m':5}
    assert design_cost(q,rates)[1]==175
    g.rooms.pop()
    assert design_cost(design_quantities(g),rates)[1]==135
    with pytest.raises(ValueError): design_cost(q,{'floor_m2':-1})



def test_wall_faces_opening_and_rake():
    from pb_vr_source_plan_scene_builder import SourceWallSegment, SourceOpeningCandidate, ExtractedSourcePlanGeometry, DocumentedVerticalEvidence
    w=SourceWallSegment('w','internal',(0,0),(4,0),.12,height_m=2.6)
    door=SourceOpeningCandidate('d','door','internal_swing',(2,0),1.,True)
    v=DocumentedVerticalEvidence(wall_height_m=2.6,ceiling_height_m=2.6,door_head_height_m=2.1,roof_pitch_deg=30.)
    g=ExtractedSourcePlanGeometry('sha','p',0,50,1.,(0,0),(4,4),(w,),(door,),(room(0,'raked'),),vertical_evidence=v,trace_summary={'external_wall_path_points':[(0,0),(4,0),(4,4),(0,4),(0,0)]})
    q=design_quantities(g,roof_axis='X')
    assert q['gross_wall_face_m2']==pytest.approx(21.424)
    assert q['opening_deduction_m2']==pytest.approx(4.2)
    assert q['net_wall_face_m2']==pytest.approx(17.848)
    assert q['raked_ceiling_m2']==pytest.approx(4/0.866025403784)
    assert design_cost(q,{'net_wall_face_m2':10,'raked_ceiling_m2':20})[1]==pytest.approx(178.48+80/0.866025403784)
    assert design_quantities(g)['raked_ceiling_m2']==0



def test_exposed_junctions_and_duplicate_wall_solids():
    from pb_live_wall_surfaces import exposed_wall_surfaces
    from pb_vr_source_plan_scene_builder import SourceWallSegment, DocumentedVerticalEvidence
    a=SourceWallSegment('a','internal',(0,0),(4,0),.2,height_m=3.)
    b=SourceWallSegment('b','internal',(2,0),(2,2),.2,height_m=3.)
    v=DocumentedVerticalEvidence(wall_height_m=3.)
    q=exposed_wall_surfaces([a,b],{},v)
    assert q['net_wall_face_m2']==pytest.approx(36.6)
    assert exposed_wall_surfaces([a,a,b],{},v)['net_wall_face_m2']==pytest.approx(q['net_wall_face_m2'])


def test_window_reveals_and_head_sill():
    from pb_live_wall_surfaces import exposed_wall_surfaces
    from pb_vr_source_plan_scene_builder import SourceWallSegment, DocumentedVerticalEvidence
    w=SourceWallSegment('w','internal',(0,0),(4,0),.2,height_m=3.)
    q=exposed_wall_surfaces([w],{'w':[{'openingKind':'window','offsetM':1.,'widthM':1.,'sillHeightM':1.,'heightM':1.}]},DocumentedVerticalEvidence(wall_height_m=3.))
    assert q['gross_wall_face_m2']==pytest.approx(25.2)
    assert q['opening_deduction_m2']==pytest.approx(2.)
    assert q['vertical_reveal_m2']==pytest.approx(.4)
    assert q['horizontal_reveal_m2']==pytest.approx(.4)
    assert q['net_wall_face_m2']==pytest.approx(24.)
