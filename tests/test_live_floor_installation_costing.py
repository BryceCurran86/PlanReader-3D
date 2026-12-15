import fitz
import pytest
from shapely.geometry import box
from pb_live_floor_installation_costing import (
    _source_installation_geometry,
    authenticate_original_finished_face_boundaries,
    authenticate_original_doorway_transitions,
    _native_installation_shapes,
)


def ring(x0,y0,x1,y1):
    return tuple(box(x0,y0,x1,y1).exterior.coords)


def original_drawings(*,gap=False,overlap=False,omit_host=False,short=False,unlayered=False):
    # Two source styles: closed native painted installation paths and
    # independently documented structural slab outline. Off-centre door.
    # Explicit geometry in the PDF, not buffer output used as input.
    with fitz.open() as doc:
        p=doc.new_page(width=200,height=200)
        slab=None if unlayered else doc.add_ocg("Structure_Slab")
        tiles=None if unlayered else doc.add_ocg("Floor_Finish_Tiles")
        vinyl=None if unlayered else doc.add_ocg("A-FLOR-FIN-VINYL")
        if not omit_host:
            kwargs={"color":(0,0,0),"width":.5}
            if slab is not None:kwargs["oc"]=slab
            p.draw_rect(fitz.Rect(10,10,110,110),**kwargs)
        a=[(10,10),(60,10),(60,50),(56,50),(56,70),(60,70),(60,110),(10,110),(10,10)]
        b=[(60,10),(110,10),(110,110),(60,110),(60,70),(56,70),(56,50),(60,50),(60,10)]
        if gap:b=[(x+1 if x==56 else x,y) for x,y in b]
        if overlap:b=[(x-1 if x==56 else x,y) for x,y in b]
        if short:a=[(x+1 if x==10 else x,y) for x,y in a]
        for poly,fill,oc in ((a,(.9,.8,.8),tiles),(b,(.8,.9,.8),vinyl)):
            kwargs={"closePath":True,"color":None,"fill":fill}
            if oc is not None:kwargs["oc"]=oc
            p.draw_polyline(poly,**kwargs)
        payload=doc.tobytes()
    with fitz.open(stream=payload,filetype="pdf") as doc:
        return doc[0].get_drawings()


def geometry(**options):
    return _source_installation_geometry(
        drawings=original_drawings(**options),viewport=box(0,0,200,200),
        faces={"tiles":ring(21,21,49,99),"vinyl":ring(71,21,99,99)},
        mm_per_pt=1.,doorways=({"opening_id":"door","finish_ids":("tiles","vinyl"),
            "aperture_ring_pdf_pts":ring(49,50,71,70),
            "closed_leaf_line_pdf_pts":((56,50),(56,70)),
            "source_evidence_ids":("source-leaf","source-frame")},))


def test_original_native_installation_coverage_uses_exact_offcentre_leaf_and_host():
    result,reason=geometry()
    assert result is not None,reason
    assert result["tiles"]["installed_area_m2"]==pytest.approx(.00492)
    assert result["vinyl"]["installed_area_m2"]==pytest.approx(.00508)
    assert result["tiles"]["clear_area_m2"]==pytest.approx(.002184)
    # Host 100×100 pt at 1 mm/pt = 0.01 m²: doorway seam allocates without gap
    # or double-count across adjacent finished faces.
    assert (result["tiles"]["installed_area_m2"]
            + result["vinyl"]["installed_area_m2"]) == pytest.approx(.01)
    assert result["tiles"]["allowance_mm"] == 11.0
    assert result["tiles"]["installed_area_m2"] > result["tiles"]["clear_area_m2"]
    assert result["tiles"]["native_finish_path_index"]!=result["vinyl"]["native_finish_path_index"]
    assert result["tiles"]["native_host_path_index"]==result["vinyl"]["native_host_path_index"]
    assert result["tiles"]["finished_face_authenticated"] is True
    assert result["tiles"]["doorway_transitions_authenticated"] is True
    assert result["tiles"]["installation_layer_mode"]=="layered"


def test_unlayered_installation_recognition_authenticates_faces_and_doorway_seam():
    hosts,finishes=_native_installation_shapes(original_drawings(unlayered=True),box(0,0,200,200))
    assert hosts and finishes
    result,reason=geometry(unlayered=True)
    assert result is not None,reason
    assert result["tiles"]["installation_layer_mode"]=="unlayered"
    assert result["tiles"]["finished_face_authenticated"] is True
    assert result["tiles"]["doorway_transitions_authenticated"] is True
    assert result["tiles"]["native_host_path_index"]==result["vinyl"]["native_host_path_index"]


def test_authenticate_finished_face_and_doorway_gates_reject_rivals():
    faces={"tiles":ring(21,21,49,99),"vinyl":ring(71,21,99,99)}
    doorways=({"opening_id":"door","finish_ids":("tiles","vinyl"),
               "aperture_ring_pdf_pts":ring(49,50,71,70),
               "closed_leaf_line_pdf_pts":((56,50),(56,70)),
               "source_evidence_ids":("source-leaf","source-frame")},)
    hosts,finishes=_native_installation_shapes(original_drawings(),box(0,0,200,200))
    owned,why=authenticate_original_finished_face_boundaries(faces,finishes,doorways)
    assert owned is not None,why
    installed=box(10,10,110,110)
    assert authenticate_original_doorway_transitions(doorways,owned,installed) is None
    assert authenticate_original_finished_face_boundaries(
        faces,finishes+[(999,box(20,20,40,40),"rival")],doorways)[0] is None
    bad={"opening_id":"door","finish_ids":("tiles","vinyl"),
         "aperture_ring_pdf_pts":ring(49,50,71,70),
         "closed_leaf_line_pdf_pts":((40,50),(40,70)),
         "source_evidence_ids":("source-leaf","source-frame")}
    assert authenticate_original_doorway_transitions((bad,),owned,installed) is not None


@pytest.mark.parametrize("options",[{"gap":True},{"overlap":True},{"omit_host":True},{"short":True},
                                    {"unlayered":True,"omit_host":True}])
def test_installation_cost_geometry_rejects_bare_concrete_overlap_missing_host_short_allowance(options):
    result,reason=geometry(**options)
    assert result is None,reason


def test_clear_reference_remains_nonbillable_and_installation_work_is_review_only():
    from pb_auto_geometry_v1219 import _takeoff_row,TAKEOFF_ROW_FIELDS,_validate_auto_rows,SOURCE_PREFIX
    common=dict(workspace_id=1,section="Flooring",location="Room",substrate="Floor",
                finish_system="Tiles",status="To review",source_page="1",confidence="Documented",notes="source proof")
    clear=_takeoff_row(**common,element="Floor area",quantity=2.184,source_reference=f"{SOURCE_PREFIX} · clear",
                       row_role="floor_area",preserve_quantity=True)
    install=_takeoff_row(**common,element="Floor finish installation",quantity=4.92,
                          source_reference=f"{SOURCE_PREFIX} · installation",row_role="",preserve_quantity=True,
                          inclusion_status="PROVISIONAL")
    _validate_auto_rows((clear,install),1)
    a,b=(dict(zip(TAKEOFF_ROW_FIELDS,x)) for x in (clear,install))
    assert a["row_role"]=="floor_area" and a["quantity"]==2.184
    assert a["inclusion_status"]=="INCLUSION"
    assert b["element"]=="Floor finish installation"
    assert b["row_role"]=="" and b["quantity"]==4.92 and b["rate_per_unit"]==0
    assert b["inclusion_status"]=="PROVISIONAL"
    # Clear reference and installation work stay distinct identities so Analyse
    # cannot bill the same finished face twice under one customer line.
    assert a["element"] != b["element"]
    assert a["source_reference"] != b["source_reference"]
    assert a["row_role"] != b["row_role"]


def test_eleven_mm_allowance_is_required_before_installation_coverage_candidates():
    from pb_cursor_flooring_allowance_boundary_shadow import (
        OWNER_FLOORING_ALLOWANCE_MM,
        derive_flooring_installation_coverage,
    )
    assert OWNER_FLOORING_ALLOWANCE_MM == 11.0
    faces = (ring(21, 21, 49, 99), ring(71, 21, 99, 99))
    denied = derive_flooring_installation_coverage(
        finished_face_rings_pdf_pts=faces,
        finish_ids=("tiles", "vinyl"),
        mm_per_pt=1.0,
        allowed_installation_rings_pdf_pts=(ring(10, 10, 110, 110),),
        closed_door_thresholds=(),
        allowance_mm=10.0,
    )
    assert denied["status"] == "ABSTAINED"
    assert denied["reason"] == "independent_scale_or_owner_allowance_unavailable"
    ok = derive_flooring_installation_coverage(
        finished_face_rings_pdf_pts=faces,
        finish_ids=("tiles", "vinyl"),
        mm_per_pt=1.0,
        allowed_installation_rings_pdf_pts=(ring(10, 10, 110, 110),),
        closed_door_thresholds=({
            "opening_id": "door",
            "finish_ids": ("tiles", "vinyl"),
            "aperture_ring_pdf_pts": ring(49, 50, 71, 70),
            "closed_leaf_line_pdf_pts": ((56, 50), (56, 70)),
            "source_evidence_ids": ("source-leaf", "source-frame"),
        },),
        allowance_mm=11.0,
    )
    assert ok["status"] == "CANDIDATE", ok.get("reason")
    assert ok["allowance_mm"] == 11.0
    assert sum(ok["installed_area_m2"]) == pytest.approx(0.01)


def test_authenticated_closed_leaf_reviews_feed_flooring_doorway_engine():
    """Drawn-opening closed-leaf receipts must reach flooring doorway auth."""
    from types import SimpleNamespace as NS
    from pb_migration_contracts import stable_contract_id
    from pb_live_floor_installation_costing import _source_doorways

    sha = "a" * 64
    page = "1"
    viewport = "view"
    aperture = (30.0, 40.0, 50.0, 60.0)
    leaf = ((40.0, 40.0), (40.0, 60.0))
    proof = {
        "source_sha256": sha,
        "page_index": 0,
        "opening_label": "D1",
        "source_swing": {
            "axis": "vertical",
            "aperture_bbox_pdf_pts": aperture,
            "closed_leaf_line_pdf_pts": leaf,
        },
    }
    eid = stable_contract_id("source_drawn_closed_leaf", proof, digest_chars=32)
    review = {
        "source_sha256": sha,
        "page_index": 0,
        "recoverable_openings": ({
            "status": "CANDIDATE",
            "opening_box_pdf_pts": aperture,
            "closed_leaf_line_pdf_pts": leaf,
            "closed_leaf_source_evidence": proof,
            "closed_leaf_source_evidence_id": eid,
        },),
        "unresolved_openings": (),
    }
    # Faces meet the aperture jambs (x=30 and x=50), not a mid-aperture seam.
    left = NS(
        canonical_floor_id="L",
        polygon_pdf_pts=ring(10, 30, 30, 70),
        bounding_wall_ids=("wall",),
        canonical_bounding_wall_ids=("wall",),
    )
    right = NS(
        canonical_floor_id="R",
        polygon_pdf_pts=ring(50, 30, 70, 70),
        bounding_wall_ids=("wall",),
        canonical_bounding_wall_ids=("wall",),
    )
    opening = NS(
        source_sha256=sha,
        page_id=page,
        viewport_id=viewport,
        host_wall_id="wall",
        canonical_opening_id="door-1",
        physical_opening_id="phys-1",
        opening_kind="door",
        geometry_complete=True,
        host_binding_record_id="bind",
        host_frame_record_id="frame",
        source_geometries=(aperture,),
    )
    wall = NS(canonical_wall_id="wall", plan_members=(), opening_identity_ids=("door-1",))
    trace = NS(
        source_sha256=sha,
        page_index=0,
        model={"rooms": [{"trace_room_id": "room"}], "openings": [{"bounds_pdf_pts": aperture}]},
    )
    claim = NS(
        canonical_walls=(wall,),
        canonical_openings=(opening,),
        canonical_source_traces=(trace,),
    )
    doors, reason = _source_doorways(claim, (left, right), (review,), sha, page, viewport)
    assert doors is not None, reason
    assert len(doors) == 1
    assert doors[0]["finish_ids"] == ("L", "R")
    assert doors[0]["closed_leaf_line_pdf_pts"] == leaf
    assert doors[0]["source_evidence_ids"][0] == eid


def test_unmatched_canonical_closure_cannot_be_treated_as_no_door():
    from types import SimpleNamespace as NS
    from pb_live_floor_installation_costing import _source_doorways
    floor=NS(canonical_floor_id="floor",polygon_pdf_pts=ring(20,20,80,80),
             bounding_wall_ids=("wall",),canonical_bounding_wall_ids=("wall",))
    wall=NS(canonical_wall_id="wall",plan_members=(),opening_identity_ids=())
    trace=NS(source_sha256="a"*64,page_index=0,
             model={"rooms":[{"trace_room_id":"room"}],
                    "openings":[{"bounds_pdf_pts":(30,19,40,21)}]})
    claim=NS(canonical_walls=(wall,),canonical_openings=(),canonical_source_traces=(trace,))
    doors,reason=_source_doorways(claim,(floor,),(),"a"*64,"1","view")
    assert doors is None and reason=="canonical_closure_without_exact_flooring_owner"
    trace.model["openings"]=[]
    assert _source_doorways(claim,(floor,),(),"a"*64,"1","view")[0]==()
    claim.canonical_source_traces=()
    assert _source_doorways(claim,(floor,),(),"a"*64,"1","view")[0] is None


def test_unresolved_original_opening_without_leaf_cannot_disappear_from_flooring():
    from types import SimpleNamespace as NS
    from pb_live_floor_installation_costing import _source_doorways
    sha="a"*64
    aperture=(30,19,40,21)
    floor=NS(canonical_floor_id="floor",polygon_pdf_pts=ring(20,20,80,80),
             bounding_wall_ids=("wall",),canonical_bounding_wall_ids=("wall",))
    wall=NS(canonical_wall_id="wall",plan_members=(),opening_identity_ids=())
    trace=NS(source_sha256=sha,page_index=0,
             model={"rooms":[{"trace_room_id":"room"}],"openings":[]})
    claim=NS(canonical_walls=(wall,),canonical_openings=(),canonical_source_traces=(trace,))
    record={"status":"ABSTAINED","opening_box_pdf_pts":aperture}
    review={"source_sha256":sha,"page_index":0,"unresolved_openings":(record,)}
    assert _source_doorways(claim,(floor,),(review,),sha,"1","view")==(
        None,"source_opening_inventory_unresolved")
    # An unrelated opening outside this floor must not suppress it.
    foreign={**record,"opening_box_pdf_pts":(100,100,110,110)}
    assert _source_doorways(claim,(floor,),({**review,"unresolved_openings":(foreign,)},),
                            sha,"1","view")[0]==()
    # An exact source-owned window is not a floor threshold.
    window=NS(source_sha256=sha,page_id="1",viewport_id="view",host_wall_id="wall",
              canonical_opening_id="window",physical_opening_id="phys-window",
              opening_kind="window",geometry_complete=True,
              host_binding_record_id="bind",host_frame_record_id="frame",
              source_geometries=(aperture,))
    claim.canonical_openings=(window,)
    wall.opening_identity_ids=("window",)
    assert _source_doorways(claim,(floor,),(review,),sha,"1","view")[0]==()
    window.geometry_complete=False
    assert _source_doorways(claim,(floor,),(review,),sha,"1","view")[0] is None
