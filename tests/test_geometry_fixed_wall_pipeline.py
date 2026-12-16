from types import SimpleNamespace
import json
import fitz
from shapely.geometry import box
import pb_geometry_fixed_wall_pipeline as fixed


def wall(bounds, i=0):
    return dict(fixed.shape(box(*bounds)),native_path_index=i)


def test_open_frame_requires_callout_two_wall_ends_and_unoccupied_gap():
    rows=[dict(layer="Enclosure_WallInternal",fill=(0,0,0),rect=(0,10,10,12)),
          dict(layer="Enclosure_WallInternal",fill=(0,0,0),rect=(100,10,110,12))]
    words=[(35,2,49,9,"2,100",0,0,0),(49,2,53,9,"x",0,0,1),(53,2,75,9,"900",0,0,2)]
    outer=box(-1,0,111,20)
    frame=fixed.open_frames(rows,words,{0,1},outer,10,[])
    assert len(frame)==1
    assert frame[0]["bounds_pdf_pts"]==(10,10,100,12)
    assert not fixed.open_frames(rows,[],{0,1},outer,10,[])
    assert not fixed.open_frames(rows,words,{0},outer,10,[])
    assert not fixed.open_frames(rows,words,{0,1},outer,10,[box(10,10,100,12)])
    assert not fixed.open_frames(rows,words,{0,1},outer,11,[])


def test_fixed_walls_keep_unlabelled_enclosures_and_inventory_unchanged():
    baseline=dict(approved_exterior=fixed.shape(box(0,0,100,100)),
        walls=[wall((0,0,100,2)),wall((0,98,100,100)),wall((0,2,2,98)),
               wall((98,2,100,98)),wall((49,2,51,98))],fills=[],
        room_labels=[dict(label="BED",bbox_pdf_pts=(15,15,20,20))],
        dimension_reference_stage=dict(scale=dict(mm_per_pt=10)))
    old=json.dumps(baseline,sort_keys=True)
    result=fixed.form_fixed_rooms(baseline,[],[],[])
    assert json.dumps(baseline,sort_keys=True)==old
    assert len(result["regions"])==2
    assert {r["role"] for r in result["regions"]}=={"named_region","unclassified_enclosed_region"}
    assert not result["unbound_labels"]
    assert not result["quantity_authorized"]


def test_ordered_document_launch_and_failed_exterior_stops_later_stages(tmp_path,monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_trace_preview as preview
    import pb_geometry_approved_interior as interior
    p=tmp_path/"original.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.new_page();doc.save(p)
    calls=[]
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",
        lambda *a,**k:SimpleNamespace(decisions=[
            SimpleNamespace(page_index=0,classification=scope.NOT_FLOOR_PLAN,is_mixed_sheet=False),
            SimpleNamespace(page_index=1,classification=scope.FLOOR_PLAN,is_mixed_sheet=False)]))
    def exterior(*a,**k):
        calls.append("exterior");assert a[1]==1 and k["exterior_only"];return {},None
    def walls(*a,**k):calls.append("walls");return {}
    def rooms(*a,progress,**k):
        calls.append("openings");progress("typed_openings_and_open_frames")
        calls.append("rooms");progress("bounded_regions_and_shared_spaces")
        return {"status":"CANDIDATE"}
    monkeypatch.setattr(preview,"source_native_trace_preview",exterior)
    monkeypatch.setattr(interior,"trace_approved_interior",walls)
    monkeypatch.setattr(fixed,"complete_fixed_wall_stage",rooms)
    report=fixed.run_ordered_geometry(p)
    assert calls==["exterior","walls","openings","rooms"]
    assert report["pages"][0]["stage_order"]==["exterior_candidate_checked","native_wall_inventory_and_hashes_locked","typed_openings_and_open_frames","bounded_regions_and_shared_spaces"]
    def fail(*a,**k):raise ValueError("exterior unresolved")
    monkeypatch.setattr(interior,"trace_approved_interior",fail)
    calls.clear()
    report=fixed.run_ordered_geometry(p)
    assert report["pages"][0]["status"]=="ABSTAINED" and calls==["exterior"]


def test_raster_legend_route_is_candidate_only_and_mixed_views_still_blocked(tmp_path,monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    import pb_geometry_approved_interior as interior
    from hashlib import sha256
    p=tmp_path/"source.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.new_page();doc.save(p)
    decisions=[SimpleNamespace(page_index=0,classification=scope.FLOOR_PLAN,is_mixed_sheet=True,
                               title="FLOOR PLAN",view_types=("floor_plan",),viewport_types=("legend",)),
               SimpleNamespace(page_index=1,classification=scope.FLOOR_PLAN,is_mixed_sheet=True,
                               title="FLOOR PLAN",view_types=("floor_plan",),viewport_types=("section",))]
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",lambda *a,**k:SimpleNamespace(decisions=decisions))
    monkeypatch.setattr(router,"classify_source_page_modality",lambda *a,**k:SimpleNamespace(route='tiled_raster_underlay'))
    calls=[]
    def fake(*a,**k):
        calls.append(a[1])
        assert k["raster_ordered_review"] and not k.get("exterior_only")
        return dict(source_sha256=sha256(p.read_bytes()).hexdigest(),page_index=a[1],
                    raster_ordered_geometry_review=dict(status="CANDIDATE",stage_order=["raster_review"],
                                                       quantity_authorized=True)),None
    monkeypatch.setattr(preview,"source_native_trace_preview",fake)
    monkeypatch.setattr(interior,"trace_approved_interior",lambda *a,**k:(_ for _ in ()).throw(AssertionError("native stage called")))
    report=fixed.run_ordered_geometry(p)
    first,second=report["pages"]
    assert calls==[0] and first["review_only"] and not first["physical_exterior_authenticated"]
    assert not first["quantity_authorized"] and not first["commercial_publishable"]
    assert second["status"]=="ABSTAINED"


def test_legend_only_vector_admission_keeps_real_mixed_views_blocked():
    from pb_geometry_approved_interior import structural_plan_with_legend_only
    base=dict(classification="floor_plan",is_mixed_sheet=True,title="PROP. FLOOR PLAN",
              view_types=("floor_plan",))
    for views in (("legend",),("floor_plan","legend")):
        assert structural_plan_with_legend_only(SimpleNamespace(**base,viewport_types=views))
    for views in (("legend","section"),("elevation",),("detail",)):
        assert not structural_plan_with_legend_only(SimpleNamespace(**base,viewport_types=views))
    assert not structural_plan_with_legend_only(SimpleNamespace(**dict(base,title=None),viewport_types=("legend",)))
