"""#4549-21..31 room/trace acceptance runtime."""
from __future__ import annotations

from pb_source_room_trace_acceptance_runtime import (
    RoomRing,
    build_source_trace_regression_packet,
    combine_open_plan_living_kitchen,
    cross_scale_invariant_check,
    emit_live_trace_steps,
    filter_green_exclusion_graphics,
    inside_finished_face_measurement_policy,
    refuse_title_block_as_walls,
    run_room_trace_acceptance_stage,
    split_rooms_by_door_thresholds,
    validate_watertight_polygon,
)


def test_21_watertight_and_self_intersection():
    ok = validate_watertight_polygon(((0, 0), (10, 0), (10, 10), (0, 10), (0, 0)))
    assert ok["watertight"] is True
    bad = validate_watertight_polygon(((0, 0), (10, 10), (10, 0), (0, 10), (0, 0)))
    assert bad["status"] == "ABSTAINED"


def test_22_23_doorway_split_and_open_plan():
    rooms = (
        RoomRing("A", ((0, 0), (5, 0), (5, 5), (0, 5), (0, 0)), split_by="doorway"),
    )
    assert split_rooms_by_door_thresholds(rooms)["furniture_splits_rejected"] == 0
    merged = combine_open_plan_living_kitchen(
        ("LIVING", "KITCHEN"), has_physical_or_marked_boundary=False,
    )
    assert merged["combined_label"] == "LIVING_KITCHEN"


def test_24_28_29_guards():
    assert filter_green_exclusion_graphics(
        wall_candidates=10, green_mask_pixels=100, green_as_wall_promotions=0,
    )["status"] == "CANDIDATE"
    assert refuse_title_block_as_walls(
        candidate_bbox=(10, 90, 90, 99), page_bounds=(0, 0, 100, 100),
    )["accepted_as_wall"] is False
    assert inside_finished_face_measurement_policy(
        measured_to="centerline",
    )["status"] == "ABSTAINED"


def test_26_27_30_31():
    assert emit_live_trace_steps(
        ({"action": "start", "evidence": "wall", "confidence": 0.8},),
    )["status"] == "CANDIDATE"
    assert cross_scale_invariant_check(
        area_a=100.0, area_b=400.0, scale_ratio=2.0,
    )["status"] == "CANDIDATE"
    pkt = build_source_trace_regression_packet(
        project_key="Lot16",
        source_sha256="a" * 64,
        before_polygon=((0, 0), (1, 0), (1, 1), (0, 0)),
        after_polygon=((0, 0), (2, 0), (2, 2), (0, 0)),
    )
    assert pkt["uses_benchmark_gold_as_input"] is False


def test_bundle():
    b = run_room_trace_acceptance_stage(
        polygon_pdf_pts=((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)),
        room_labels=("LIVING",),
        wall_candidates=3,
        green_mask_pixels=10,
        measured_to="inside_finished_face",
        area_a=1.0,
        area_b=1.0,
        scale_ratio=1.0,
        project_key="3Laurel",
        source_sha256="b" * 64,
        candidate_bbox=(20, 20, 40, 40),
        page_bounds=(0, 0, 100, 100),
        trace_steps=({"action": "step", "evidence": "e", "confidence": 0.5},),
    )
    assert b["measurement_authorized"] is False
    assert "21" in b["tasks_covered"]


def test_source_trace_packet_supports_unseen_projects_without_source_exceptions():
    for project in ("New project 847", "Brisbane tower", "other_2027"):
        packet = build_source_trace_regression_packet(
            project_key=project,
            source_sha256="0123456789abcdef" * 4,
            before_polygon=((0, 0), (10, 0), (10, 10), (0, 0)),
            after_polygon=((0, 0), (11, 0), (11, 11), (0, 0)),
        )
        assert packet["status"] == "CANDIDATE"
        assert packet["project_key"] == project
        assert packet["commercial_publishable"] is False


def test_source_trace_packet_rejects_missing_key_and_malformed_sha():
    inputs = (("", "a" * 64, "project_key_required"),
              ("Some project", "g" * 64, "source_sha_required"),
              ("Some project", "z", "source_sha_required"))
    for project, sha, reason in inputs:
        packet = build_source_trace_regression_packet(
            project_key=project, source_sha256=sha,
            before_polygon=(), after_polygon=(),
        )
        assert packet["status"] == "ABSTAINED"
        assert packet["reason"] == reason


def test_runtime_integrates_generic_open_plan_section_ownership():
    from pb_source_room_trace_acceptance_runtime import run_room_trace_acceptance_stage
    args = dict(room_labels=("FOOD PREP","WASH UP"),
                polygon_pdf_pts=((0,0),(100,0),(100,100),(0,100)),
                physical_room_id="shared",
                native_words=((10,20,20,30,"FOOD",0,0,0),(21,20,35,30,"PREP",0,0,1),
                              (10,60,20,70,"WASH",1,0,0),(21,60,35,70,"UP",1,0,1)))
    result = run_room_trace_acceptance_stage(**args)["open_plan"]
    assert result["physical_room_count"] == 1
    assert len(result["source_section_ownership"]["sections"]) == 2
    assert not result["invented_partition"]
    separated = run_room_trace_acceptance_stage(
        **args, has_physical_or_marked_boundary=True)["open_plan"]
    assert separated["physical_room_count"] == 2
    assert "source_section_ownership" not in separated


def test_source_section_review_bridge_keeps_floor_and_ceiling_independent():
    from types import SimpleNamespace as N
    from pb_migration_contracts import EvidenceResolutionStatus as S
    from pb_source_room_trace_acceptance_runtime import review_original_section_quantity
    words = ((10,10,20,15,"FOOD",0,0,0),(21,10,35,15,"PREP",0,0,1),
             (10,60,20,65,"WASH",1,0,0),(21,60,35,65,"UP",1,0,1))
    page = N(get_text=lambda mode:words, get_drawings=lambda:())
    ring = N(status=S.CANDIDATE, hole_count=0, record_id="shared",
             polygon_pdf_pts=((0,0),(100,0),(100,100),(0,100)),
             edge_owner_ids=(("wall",),)*4)
    rings = N(status=S.CANDIDATE, rings=(ring,), closures=())
    floor = review_original_section_quantity([page],source_sha256="a"*64,
        page_id="1",room_label="FOOD PREP",family="floor",ring_result=rings)
    ceiling = review_original_section_quantity([page],source_sha256="a"*64,
        page_id="2",room_label="FOOD PREP",family="ceiling",ring_result=rings)
    assert floor["status"] == "CANDIDATE"
    assert floor["source_section_ownership"]["physical_room_id"] == "shared"
    assert floor["quantity_scope"] == "shared_physical_room"
    assert floor["quantity_owner_count"] == 1
    assert floor["measurement_owner_ring_id"] == "shared"
    assert floor["section_label_is_measurement_boundary"] is False
    assert not floor["independent_section_quantities_required"]
    other = review_original_section_quantity([page],source_sha256="a"*64,
        page_id="1",room_label="WASH UP",family="floor",ring_result=rings)
    assert other["measurement_owner_ring_id"] == floor["measurement_owner_ring_id"]
    assert other["quantity_owner_count"] == 1
    assert other["candidate_area_m2"] is None
    assert not other["commercial_publishable"]
    assert floor["candidate_area_m2"] is None
    assert not floor["commercial_publishable"]
    assert ceiling["status"] == "ABSTAINED"


def test_closed_native_finish_zone_requires_own_label_and_explicit_layer():
    import fitz
    from pb_source_room_trace_acceptance_runtime import authenticate_marked_section_boundaries
    owner = {"physical_room_id":"shared", "sections": (
        {"section_id":"a","label_bounds_pdf_pts":(10,10,20,20)},
        {"section_id":"b","label_bounds_pdf_pts":(60,10,70,20)})}
    parent=((0,0),(100,0),(100,100),(0,100))
    path={"layer":"Floor Finish Boundary", "type":"s","stroke_opacity":1.,
          "width":.5,"items":[("re",fitz.Rect(0,0,50,100),1)]}
    result=authenticate_marked_section_boundaries([path],owner,parent,family="floor")
    assert len(result)==1 and result[0].source_section_id=="a"
    assert authenticate_marked_section_boundaries([path],owner,parent,family="ceiling")==()
    assert authenticate_marked_section_boundaries([path,path],owner,parent,family="floor")==()
    assert authenticate_marked_section_boundaries([dict(path,layer="Furniture")],owner,parent,family="floor")==()
    partial=dict(path,items=[("l",fitz.Point(50,0),fitz.Point(50,100))])
    assert authenticate_marked_section_boundaries([partial],owner,parent,family="floor")==()
    whole=dict(path,items=[("re",fitz.Rect(0,0,100,100),1)])
    assert authenticate_marked_section_boundaries([whole],owner,parent,family="floor")==()


def test_unlayered_native_section_cycle_requires_source_finish_occurrence():
    import fitz
    from pb_source_room_trace_acceptance_runtime import recover_unlayered_section_boundaries
    owner = {"physical_room_id":"shared", "sections": (
        {"section_id":"a","label_bounds_pdf_pts":(10,10,20,20)},
        {"section_id":"b","label_bounds_pdf_pts":(60,10,70,20)})}
    parent=((0,0),(100,0),(100,100),(0,100))
    points=((0,0),(50,0),(50,100),(0,100))
    paths=[{"type":"s","stroke_opacity":1.,"width":.5,"color":(0,0,0),
            "items":[("l",fitz.Point(*a),fitz.Point(*b))]}
           for a,b in zip(points,points[1:]+points[:1])]
    words=((25,30,35,40,"FT3",2,0,0),)
    def run(ink,marks=words):
        return recover_unlayered_section_boundaries(ink,owner,parent,
            family="floor",native_words=marks,finish_code="FT3")
    result=run(paths)
    assert len(result)==1 and result[0].source_section_id=="a"
    assert run(paths[:-1])==()
    assert run(paths,())==()
    assert run(paths,words+((30,50,40,60,"FT3",3,0,0),))==()
    assert run(paths,((55,30,65,40,"FT3",2,0,0),))==()


def test_bounded_parent_recovery_preserves_source_indices_and_rejects_competing_rings():
    from types import SimpleNamespace as N
    from pb_migration_contracts import EvidenceResolutionStatus as S
    from pb_source_room_trace_acceptance_runtime import recover_bounded_section_parent
    words=((10,10,20,15,"FOOD",0,0,0),(21,10,35,15,"PREP",0,0,1),
           (10,60,20,65,"WASH",1,0,0),(21,60,35,65,"UP",1,0,1))
    drawings=({"rect":(900,900,910,910)},{"rect":(0,0,100,100)})
    calls=[]
    def build(scope,**kw):
        assert scope[0]=={} and scope[1] is drawings[1]
        assert kw["wall_end_stroke_closures"]
        calls.append(1)
        ring=N(status=S.CANDIDATE,hole_count=0,record_id="r",
            polygon_pdf_pts=((0,0),(100,0),(100,100),(0,100)),
            edge_owner_ids=(("wall",),)*4,bounding_closure_ids=())
        return N(status=S.CANDIDATE,rings=(ring,),closures=())
    result=recover_bounded_section_parent(drawings,words,label="FOOD PREP",
        labels=("FOOD PREP","WASH UP"),source_sha256="a"*64,page_index=0,builder=build)
    assert result and result[1]["physical_room_id"]=="r"
    assert len(calls)==3

def test_three_named_sections_have_one_quantity_owner():
    from pb_source_room_trace_acceptance_runtime import combine_open_plan_sections
    result=combine_open_plan_sections(("FOOD PREP","DRY STORE","WASH UP"),
        has_physical_or_marked_boundary=False)
    assert result["physical_room_count"]==result["quantity_owner_count"]==1
    assert result["quantity_scope"]=="shared_physical_room"
    assert not result["independent_section_quantities_required"]

def test_customer_review_consumes_native_connected_room_with_wall_island():
    from types import SimpleNamespace as N
    from pb_migration_contracts import EvidenceResolutionStatus as S
    from pb_source_room_trace_acceptance_runtime import review_original_section_quantity
    words=((10,10,20,15,"PREP",0,0,0),(70,60,80,65,"STORE",1,0,0))
    page=N(get_text=lambda mode:words,get_drawings=lambda:())
    holes=(((40,40),(60,40),(60,60),(40,60)),)
    ring=N(status=S.CANDIDATE,hole_count=1,record_id="shared",
        polygon_pdf_pts=((0,0),(100,0),(100,100),(0,100)),
        interior_hole_rings_pdf_pts=holes,edge_owner_ids=(("wall",),)*4)
    rings=N(status=S.CANDIDATE,rings=(ring,),closures=())
    review=review_original_section_quantity([page],source_sha256="a"*64,
        page_id="1",room_label="PREP",family="floor",ring_result=rings)
    assert review["quantity_scope"]=="shared_physical_room"
    assert review["section_labels"]==("PREP","STORE")
    assert review["interior_holes_pdf_pts"]==holes
    assert review["source_section_ownership"]["parent_area_pdf_pt2"]==9600
    assert not review["commercial_publishable"]


def test_finish_sections_respect_parent_structural_exclusions():
    import fitz
    from pb_source_room_trace_acceptance_runtime import (
        authenticate_marked_section_boundaries, recover_unlayered_section_boundaries)
    owner = {"physical_room_id":"shared", "sections": (
        {"section_id":"a","label_bounds_pdf_pts":(10,10,20,20)},
        {"section_id":"b","label_bounds_pdf_pts":(80,10,90,20)})}
    parent=((0,0),(100,0),(100,100),(0,100))
    holes=(((55,40),(65,40),(65,60),(55,60)),)
    def path(right,layer=None):
        return {"layer":layer,"type":"s","stroke_opacity":1.,
                "width":.5,"color":(0,0,0),"items":[("re",fitz.Rect(0,0,right,100),1)]}
    for family in ("floor","ceiling"):
        def named(right):
            return authenticate_marked_section_boundaries(
                [path(right,family+" finish boundary")],owner,parent,
                family=family,interior_holes=holes)
        assert len(named(50))==1
        assert named(70)==()
        def unnamed(right):
            return recover_unlayered_section_boundaries(
                [path(right)],owner,parent,family=family,interior_holes=holes,
                native_words=((25,30,35,40,"F1",2,0,0),),finish_code="F1")
        assert len(unnamed(50))==1
        assert unnamed(70)==()


def test_explicit_finish_zone_rejects_duplicate_labels_and_equipment_layers():
    import fitz
    from pb_source_room_trace_acceptance_runtime import authenticate_marked_section_boundaries
    parent = ((0,0),(100,0),(100,100),(0,100))
    row = {"section_id":"a","label_bounds_pdf_pts":(10,10,20,20)}
    owner = {"physical_room_id":"room","sections":(row,)}
    path = {"layer":"Floor Finish Boundary","type":"s","stroke_opacity":1.,
            "width":.5,"items":[("re",fitz.Rect(0,0,50,100),1)]}
    assert len(authenticate_marked_section_boundaries([path],owner,parent,family="floor")) == 1
    assert not authenticate_marked_section_boundaries([path],dict(owner,sections=(row,row)),parent,family="floor")
    for kind in ("equipment","fixture","furniture"):
        assert not authenticate_marked_section_boundaries([dict(path,layer="Floor Finish Boundary "+kind)],owner,parent,family="floor")
    outside = dict(row,label_bounds_pdf_pts=(0,10,20,20))
    assert not authenticate_marked_section_boundaries([path],dict(owner,sections=(outside,)),parent,family="floor")


import pytest


@pytest.mark.parametrize("family", ("floor", "ceiling"))
def test_native_pdf_closepath_is_source_owned_not_invented(family):
    import fitz
    from pb_source_room_trace_acceptance_runtime import (
        authenticate_marked_section_boundaries, recover_unlayered_section_boundaries)
    parent=((0,0),(100,0),(100,100),(0,100))
    owner={"physical_room_id":"p", "sections":({"section_id":"a", "label_bounds_pdf_pts":(10,10,20,20)},)}
    pts=[fitz.Point(*p) for p in ((0,0),(50,0),(50,100),(0,100))]
    path=dict(type="s", stroke_opacity=1., width=.5, color=(0,0,0), closePath=True,
              items=[("l",a,b) for a,b in zip(pts,pts[1:])])
    named=dict(path,layer=family+" finish boundary")
    assert len(authenticate_marked_section_boundaries([named],owner,parent,family=family))==1
    assert not authenticate_marked_section_boundaries([dict(named,closePath=False)],owner,parent,family=family)
    def recover(p):
        return recover_unlayered_section_boundaries([p],owner,parent,family=family,
            native_words=((25,30,35,40,"F1",2,0,0),),finish_code="F1")
    assert len(recover(path))==1
    assert not recover(dict(path,closePath=False))
    assert not recover(dict(path,items=path["items"][::2]))


def test_material_owned_region_does_not_require_room_label_inside():
    import fitz
    from pb_source_room_trace_acceptance_runtime import recover_material_owned_section_candidates
    parent=((0,0),(100,0),(100,100),(0,100))
    owner={"physical_room_id":"shared", "sections":({"section_id":"room", "label_bounds_pdf_pts":(5,5,15,15)},)}
    path={"type":"s", "stroke_opacity":1., "width":.5, "color":(0,0,0),
          "items":[("re",fitz.Rect(50,0,100,100),1)]}
    words=((65,30,75,40,"F1",2,0,0),)
    for family in ("floor","ceiling"):
        def run(ink, marks):
            return recover_material_owned_section_candidates(ink,owner,parent,
                family=family,native_words=marks,finish_code="F1")
        result=run([path],words)
        assert len(result)==1
        assert result[0].source_section_id!="room"
        assert not run([path],words+((80,60,90,70,"F1",3,0,0),))
        assert not run([path],((5,30,15,40,"F1",2,0,0),))
        assert not run([dict(path,layer="Equipment")],words)


def test_review_retries_dark_wall_tracer_when_unrelated_ring_exists(monkeypatch):
    from types import SimpleNamespace as N
    from pb_migration_contracts import EvidenceResolutionStatus as S
    import pb_source_room_trace_acceptance_runtime as runtime
    import pb_layered_wall_doorway_room_ring_shadow as tracer
    words=((10,10,20,15,"PREP",0,0,0),(70,60,80,65,"STORE",1,0,0))
    page=N(get_text=lambda mode:words,get_drawings=lambda:())
    def ring(name, coords):
        return N(status=S.CANDIDATE,hole_count=0,record_id=name,polygon_pdf_pts=coords,
                 edge_owner_ids=(("wall",),)*4,bounding_closure_ids=())
    unrelated=ring("other",((200,200),(300,200),(300,300),(200,300)))
    parent=ring("shared",((0,0),(100,0),(100,100),(0,100)))
    note=N(bbox_pdf_pts=(40,40,50,50))
    monkeypatch.setattr(runtime,"selected_view_opening_words",lambda *a,**k:(note,))
    calls=[]
    def build(drawings,**kwargs):
        calls.append(kwargs)
        return N(status=S.CANDIDATE,rings=(parent if kwargs.get("dark_painted_wall_source") else unrelated,),closures=())
    monkeypatch.setattr(tracer,"build_layered_wall_doorway_room_rings",build)
    review=runtime.review_original_section_quantity([page],source_sha256="a"*64,page_id="1",room_label="PREP",family="floor")
    assert review["quantity_scope"]=="shared_physical_room"
    assert review["section_labels"]==("PREP","STORE")
    assert len(calls)==2 and calls[1]["aperture_complete_closures"]
    assert calls[1]["wall_end_stroke_closures"]
    assert calls[1]["source_opening_words"]==(note,)
    assert not review["commercial_publishable"]


def test_directed_opening_boundary_keeps_group_and_excludes_other_room():
    from types import SimpleNamespace as N
    from shapely.geometry import box, Polygon
    from pb_source_room_trace_acceptance_runtime import recover_directed_opening_boundary
    parent=box(0,0,100,100).difference(box(49,0,51,30).union(box(49,70,51,100)))
    ring=N(record_id="r",polygon_pdf_pts=tuple(parent.exterior.coords)[:-1],interior_hole_rings_pdf_pts=())
    words=((10,10,20,15,"PREP",0,0,0),(10,40,20,45,"WASH",1,0,0),(10,80,20,85,"STORE",2,0,0),(80,40,90,45,"SALES",3,0,0))
    gap=dict(horizontal=False,band_pdf_pts=(49,51),gap_interval_pdf_pts=(30,70),source_path_side_partition_proven=True,left_wall_native_path_indices=(1,),right_wall_native_path_indices=(2,))
    def run(gaps):
        return recover_directed_opening_boundary(N(rings=(ring,),unresolved_gap_witnesses=gaps),words,required_labels=("PREP","WASH","STORE"),excluded_labels=("SALES",))
    result=run((gap,))
    assert result and Polygon(result["parent_polygon_pdf_pts"]).area==4900
    assert not result["invented_wall"] and not result["commercial_publishable"]
    assert run((dict(gap,source_path_side_partition_proven=False),)) is None
    assert run((dict(gap,gap_interval_pdf_pts=(35,65)),)) is None


def test_directed_recovery_rejects_truncated_gap_inventory():
    from types import SimpleNamespace as N
    from pb_source_room_trace_acceptance_runtime import recover_directed_opening_boundary
    words=((10,10,20,15,"PREP",0,0,0),(80,40,90,45,"SALES",1,0,0))
    r=N(rings=(),unresolved_gap_witnesses=(),unresolved_gap_witness_count=65)
    assert recover_directed_opening_boundary(r,words,required_labels=("PREP",),excluded_labels=("SALES",)) is None


def test_directed_wall_end_to_perpendicular_host():
    from types import SimpleNamespace as N
    from shapely.geometry import box,Polygon
    from pb_source_room_trace_acceptance_runtime import recover_directed_opening_boundary
    parent=box(0,0,100,100).difference(box(49,0,51,70))
    coords=tuple(parent.exterior.coords)[:-1]
    ring=N(record_id="r",polygon_pdf_pts=coords,interior_hole_rings_pdf_pts=(),edge_owner_ids=tuple((f"layered_wall_strip:{i}",) for i in range(len(coords))))
    words=((10,10,20,15,"PREP",0,0,0),(10,40,20,45,"WASH",1,0,0),(10,80,20,85,"STORE",2,0,0),(80,40,90,45,"SALES",3,0,0))
    r=N(rings=(ring,),unresolved_gap_witnesses=())
    result=recover_directed_opening_boundary(r,words,required_labels=("PREP","WASH","STORE"),excluded_labels=("SALES",))
    assert result and result["measurement_threshold"]["kind"]=="native_wall_end_to_opposing_face"
    assert Polygon(result["parent_polygon_pdf_pts"]).area==4930
    ring.edge_owner_ids=tuple(() for _ in coords)
    assert recover_directed_opening_boundary(r,words,required_labels=("PREP","WASH","STORE"),excluded_labels=("SALES",)) is None


def test_registered_directed_perimeter_requires_target_geometry_and_finish(monkeypatch):
    import pb_source_cross_view_floor_correspondence_shadow as reg
    from pb_source_room_trace_acceptance_runtime import register_directed_perimeter_to_finish
    from types import SimpleNamespace as N
    import fitz
    plan={"status":"CANDIDATE","parent_polygon_pdf_pts":((0,0),(50,0),(50,80),(0,80)),"measurement_threshold":{"kind":"native_wall_end_to_opposing_face","endpoints_pdf_pts":((50,50),(50,80))}}
    # Complete opposing face on the independent sheet, with distinctive labels.
    drawings=[{"color":(0,0,0),"items":[("re",fitz.Rect(100,200,150,280),1)]}]
    words=((105,205,115,210,"PREP",0,0,0),(105,240,115,245,"WASH",1,0,0),(120,240,125,245,"FT3",2,0,0),(170,240,180,245,"SALES",3,0,0))
    monkeypatch.setattr(reg,"rank_registrations",lambda *a,**kw:[{"orientation":"identity","scale":1,"dx":100,"dy":200,"min_support_pt":1000}])
    monkeypatch.setattr(reg,"null_support",lambda *a,**kw:{"max":1})
    def run(ds,ws):return register_directed_perimeter_to_finish(plan,ds,ws,required_labels=("PREP","WASH"),excluded_labels=("SALES",),finish_code="FT3")
    result=run(drawings,words)
    assert result and result["registration_translation_pdf_pts"]==(100,200)
    assert not result["measurement_authorized"]
    assert run(drawings,tuple(w for w in words if w[4]!="FT3")) is None
    assert run([],words) is None
    # Repeated room label in an exterior note must not suppress the one
    # wholly contained physical label; two in the parent remain ambiguous.
    assert run(drawings, (*words, (200,210,215,215,"PREP",4,0,0)))["independently_present_labels"] == ("PREP","WASH")
    assert run(drawings, (*words, (130,220,140,225,"PREP",4,0,0))) is None
    assert run(drawings, (*words, (145,220,155,225,"PREP",4,0,0))) is None
    assert run(drawings, (*words, (130,220,140,225,"SALES",4,0,0))) is None
    assert run(drawings, (*words, (145,220,155,225,"SALES",4,0,0))) is None


def test_registered_face_reconstruction_rejects_ambiguous_or_missing_faces():
    from pb_source_room_trace_acceptance_runtime import resolve_registered_finished_face_polygon as f
    ring=((0,0),(50,0),(50,60),(0,60))
    matches=[dict(axis=a,source_coord=c,alternatives=((v,1.),)) for a,c,v in (("H",0,101),("V",50,150),("H",60,160),("V",0,100))]
    result=f(ring,matches,(100,100))
    assert result and result["finished_face_candidate_area_pdf_pts2"]==2950
    assert not result["target_finished_geometry_authenticated"]
    assert f(ring,matches[:-1],(100,100)) is None
    matches[0]["alternatives"]=((99,1.),(101,1.))
    assert f(ring,matches,(100,100)) is None


def test_registered_exclusions_require_native_label_inside_and_unambiguous_legend():
    from pb_source_room_trace_acceptance_runtime import classify_registered_exclusions as f
    h=((0,0),(20,0),(20,20),(0,20)); h2=((30,30),(40,30),(40,40),(30,40))
    words=[(4,4,10,10,"BT",0,0,0),(41,31,45,34,"BT",1,0,0)]
    result=f((h,h2),words,["BT","BUCKET TRAP - REFER HYD. ENG. DETAILS"])
    assert [r["classification"] for r in result["exclusion_classifications"]]==["nonstructural_fixture","unresolved"]
    assert result["structural_holes_pdf_pts"]==()
    assert not result["target_interior_exclusions_authenticated"]
    assert f((h,),words,["BT","COLUMN"])["exclusion_classifications"][0]["classification"]=="unresolved"
    assert f((h,),words,["BT","BUCKET TRAP","BT","HAND BASIN"])["exclusion_classifications"][0]["classification"]=="unresolved"


def test_source_symbol_holes_require_geometric_ownership():
    import fitz
    import math
    from pb_source_room_trace_acceptance_runtime import classify_architectural_symbol_holes as classify
    def mask(x,y,X,Y):
        r=fitz.Rect(x,y,X,Y)
        return {"rect":r,"fill":(1.,1.,1.),"fill_opacity":1,"items":[("re",r,1)]}
    def stroke(a,b):
        return {"color":(0.,0.,0.),"items":[("l",fitz.Point(*a),fitz.Point(*b))]}
    def rect(x,y,X,Y):return ((x,y),(X,y),(X,Y),(x,Y))
    draws=[mask(0,-2,50,2),mask(100,100,125,125)]
    arc=[(50+50*math.cos(math.pi+i*math.pi/18),50*math.sin(math.pi+i*math.pi/18)) for i in range(10)]
    draws.extend(stroke(a,b) for a,b in zip(arc,arc[1:]))
    pts=[(112+10*math.cos(i*math.pi/8),112+10*math.sin(i*math.pi/8)) for i in range(17)]
    draws.extend(stroke(a,b) for a,b in zip(pts,pts[1:]))
    holes=[rect(0,-2,50,2),rect(101,101,103,121),rect(101,122,123,124),rect(200,200,210,210)]
    words=[(127,108,135,116,"HB")];legend=["HB","HAND BASIN - REFER HYD. ENG. DETAILS"]
    rows=classify(holes,draws,words,legend)
    assert [r["classification"] for r in rows]==["nonstructural_door_leaf","nonstructural_fixture","nonstructural_fixture","unresolved"]
    assert all(not r["structural_deduction_authorized"] for r in rows)
    assert classify(holes,draws[:2],words,legend)[0]["classification"]=="unresolved"
    assert classify(holes,draws,words,["HB","COLUMN"])[1]["classification"]=="unresolved"


def test_native_annotation_leader_requires_arrow_bend_and_prose():
    import fitz
    from pb_source_room_trace_acceptance_runtime import recover_native_annotation_leader_paths as f
    def stroke(a,b):return {"type":"s","color":(0.,0.,0.),"width":.48,"items":[("l",fitz.Point(*a),fitz.Point(*b))]}
    ds=[stroke((50,0),(45,5)),stroke((50,0),(45,-5)),stroke((50,0),(0,0)),stroke((0,0),(0,20)),stroke((0,20),(0,40)),stroke((20,20),(20,40))]
    words=[(-5,41,5,48,"INSTALL"),(-5,49,5,56,"FANS")]
    assert f(ds,words)==frozenset(range(5))
    assert not f(ds,[])
    assert not f(ds[1:],words)
    assert not f(ds+[stroke((0,20),(-10,20))],words)


def test_nested_mechanical_frames_preserve_crossing_structural_stroke():
    from shapely.geometry import LineString, box
    from pb_source_room_trace_acceptance_runtime import recover_nested_mechanical_frame_paths
    strokes=[]
    for x,y,X,Y in [(0,0,100,50),(3,3,97,47)]:
        points=[(x,y),(X,y),(X,Y),(x,Y),(x,y)]
        for a,b in zip(points,points[1:]):strokes.append((len(strokes),LineString([a,b])))
    strokes.append((8,LineString([(80,-10),(80,60)])))
    face,ids=recover_nested_mechanical_frame_paths(strokes,box(40,20,50,30))
    assert face.bounds==(0,0,100,50)
    assert ids==set(range(8))
    assert recover_nested_mechanical_frame_paths(strokes[:7],box(40,20,50,30)) is None


def test_registered_viewport_match_only_float_precision():
    from shapely.geometry import box
    from pb_source_room_trace_acceptance_runtime import registered_polygon_within_viewport
    extent = (10, 20.00008, 100, 200)
    polygon = box(10, 20, 50, 150)
    before = polygon.area
    assert registered_polygon_within_viewport(polygon, extent)
    assert polygon.area == before
    assert not registered_polygon_within_viewport(box(10, 19.99, 50, 150), extent)
    assert not registered_polygon_within_viewport(box(10, 20, 101, 150), extent)


def test_native_capped_opening_face_recovery_requires_both_jambs():
    import fitz
    from pb_source_room_trace_acceptance_runtime import native_capped_opening_face_segments
    with fitz.open() as doc:
        page=doc.new_page(width=300,height=300)
        for a,b in [((20,100),(80,100)),((20,106),(80,106)),((120,100),(200,100)),((120,106),(200,106)),((80,100),(80,106)),((120,100),(120,106))]:
            page.draw_line(a,b,width=.5)
        ds=page.get_drawings()
        rows=native_capped_opening_face_segments(ds)
        assert len(rows)==2
        assert all(r["topology_only"] and len(r["source_path_ids"])==6 for r in rows)
        assert any(r["segment"]==dict(x1=80,y1=100,x2=120,y2=100) for r in rows)
        assert not native_capped_opening_face_segments(ds[:-1])


def test_net_exclusion_reconciliation_requires_native_identity_and_target_clearance():
    from copy import deepcopy
    from pb_source_room_trace_acceptance_runtime import reconcile_registered_net_exclusions as f
    hole=((1,1),(2,1),(2,2),(1,2));moved=tuple((x+10,y+20) for x,y in hole)
    c=dict(registration={"is_unique":True},registration_translation_pdf_pts=(10,20),interior_holes_pdf_pts=(moved,),architectural_exclusion_classifications=({"classification":"nonstructural_fixture","legend_code":"HB","source_path_ids":(4,5),"polygon_pdf_pts":hole,"structural_deduction_authorized":False},),exclusion_classifications=({"classification":"unresolved","polygon_pdf_pts":moved,"structural_deduction_authorized":False},),target_clearance_review={"status":"CLEARANCE_REVIEW_NO_REMAINING_STRIPS","resolved":(),"unresolved":()})
    assert f(c)["status"]=="NET_EXCLUSION_REVIEW_CORROBORATED"
    assert f(c)["structural_holes_pdf_pts"]==()
    assert not f(c)["commercial_publishable"]
    bad=deepcopy(c);bad["architectural_exclusion_classifications"][0]["classification"]="unresolved";assert f(bad)["status"]=="ABSTAIN"
    bad=deepcopy(c);bad["target_clearance_review"]["unresolved"]=[{"source_path_ids":(8,)}];assert f(bad)["status"]=="ABSTAIN"
    bad=deepcopy(c);bad["registration_translation_pdf_pts"]=(11,20);assert f(bad)["status"]=="ABSTAIN"
    bad=deepcopy(c);bad["exclusion_classifications"][0].update(classification="nonstructural_fixture",legend_code="BT");assert f(bad)["status"]=="ABSTAIN"
    bad=deepcopy(c);bad["architectural_exclusion_classifications"][0]["source_path_ids"]=();assert f(bad)["status"]=="ABSTAIN"


def test_native_capped_opening_with_opposite_face_bridge():
    import fitz
    from pb_source_room_trace_acceptance_runtime import native_capped_opening_face_segments
    with fitz.open() as doc:
        page=doc.new_page(width=300,height=300)
        for a,b in [((20,100),(80,100)),((20,106),(80,106)),((120,100),(200,100)),((120,106),(200,106)),((80,100),(80,106)),((120,100),(120,106)),((80,106),(120,106))]:
            page.draw_line(a,b,width=.5)
        rows=native_capped_opening_face_segments(page.get_drawings())
        assert len(rows)==1
        assert rows[0]["segment"]==dict(x1=80,y1=100,x2=120,y2=100)
        assert 6 in rows[0]["source_path_ids"]
        assert rows[0]["topology_only"]


def test_registered_face_coverage_requires_complete_native_perimeter():
    import fitz
    from pb_source_room_trace_acceptance_runtime import authenticate_registered_face_coverage as f
    ring=((10,10),(90,10),(90,90),(10,90))
    c=dict(registration={"is_unique":True},registration_translation_pdf_pts=(0,0),finished_face_candidate_pdf_pts=ring)
    threshold=dict(kind="native_wall_end_to_opposing_face",topology_only=True,cap_owner_ids=("cap",),opposing_face_owner_ids=("host",),endpoints_pdf_pts=((90,10),(90,90)))
    with fitz.open() as doc:
        page=doc.new_page(width=150,height=150)
        for a,b in ((ring[0],ring[1]),(ring[2],ring[3]),(ring[3],ring[0])):page.draw_line(a,b,width=.5)
        ds=page.get_drawings()
        result=f(c,ds,threshold)
        assert result["status"]=="FINISHED_FACE_COVERAGE_CORROBORATED"
        assert len(result["edge_receipts"])==4
        assert not result["commercial_publishable"]
        assert f(c,ds[:-1],threshold)["status"]=="ABSTAIN"
        assert f(c,ds,{**threshold,"cap_owner_ids":()})["status"]=="ABSTAIN"
        assert f(c,ds,{**threshold,"endpoints_pdf_pts":((89,10),(89,90))})["status"]=="ABSTAIN"


def test_original_section_review_rejects_mismatched_immutable_payload_before_decoding():
    from pb_source_room_trace_acceptance_runtime import review_original_section_quantity
    r=review_original_section_quantity(None,source_sha256="0"*64,page_id="1",room_label="ROOM",family="floor",source_bytes=b"foreign")
    assert r["reason"]=="immutable_source_bytes_mismatch"
    assert not r["measurement_authorized"]


def test_directed_finish_target_does_not_short_circuit_independent_registration(monkeypatch):
    from types import SimpleNamespace as N
    import pb_source_room_trace_acceptance_runtime as runtime
    import pb_source_open_plan_room_ring_shadow as audit
    import pb_layered_wall_doorway_room_ring_shadow as rings
    import pb_source_interior_face_open_plan_runtime as labels
    page=N(get_text=lambda mode=None: (),get_drawings=lambda: ())
    ring=N(rings=())
    monkeypatch.setattr(labels,"_open_section_labels_present",lambda words:("PREP",))
    monkeypatch.setattr(runtime,"selected_view_opening_words",lambda *a,**k:())
    monkeypatch.setattr(rings,"build_layered_wall_doorway_room_rings",lambda *a,**k:ring)
    monkeypatch.setattr(audit,"audit_open_plan_room_rings",lambda *a,**k:N(connected_physical_rooms=(),source_section_ownership=(),unresolved_connected_components=()))
    monkeypatch.setattr(runtime,"recover_directed_opening_boundary",lambda *a,**k:{"parent_polygon_pdf_pts":((0,0),(10,0),(10,10),(0,10))})
    calls=[]
    monkeypatch.setattr(runtime,"register_directed_perimeter_to_finish",lambda *a,**k:calls.append(k) or None)
    for family in ("floor","ceiling"):
        result=runtime.review_original_section_quantity([page,page],source_sha256="a"*64,page_id="2",room_label="PREP",family=family,ring_result=ring,finish_code="F1",required_labels=("PREP",),excluded_labels=("SALES",),architectural_page_id="1")
        assert result["reason"]=="directed_native_opening_threshold_unresolved"
        assert not result["commercial_publishable"]
    assert len(calls)==2
