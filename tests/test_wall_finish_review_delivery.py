import pytest
from shapely.geometry import box

from pb_wall_finish_section_allocation import WallFinishRegion, review_elevation_finish_region_geometry
from pb_wall_finish_review_delivery import project_registered_finish_review


def review(split_horizontal=True):
    gross=box(0,0,4,2.4)
    host=box(100,100,500,340)
    shapes=(box(100,220,500,340),box(100,100,500,220)) if split_horizontal else (
        box(100,100,300,340),box(300,100,500,340))
    regions=(WallFinishRegion("tile","WT1","tile",shapes[0]),
             WallFinishRegion("paint","IPF2","paint",shapes[1]))
    result=review_elevation_finish_region_geometry(gross=gross,net=gross,
        host=host,source_regions=regions,metres_per_point=.01)
    return {**result,"status":"CANDIDATE","reason":"registered_wall_finish_sections_net_reconciled",
            **{k:k for k in ("document_id","revision_id","source_sha256","snapshot_id",
              "physical_face_id","physical_wall_id","wall_local_frame_id",
              "wall_face_mapping_record_id","gross_record_id","net_record_id","scale_record_id")},
            "sections":tuple({**r,"source_region":{"face_id":"physical_face_id",
                "source_sha256":"source_sha256","definition_id":"def","occurrence_ids":("mark",)}}
                for r in result["sections"])}


def test_equal_area_and_geometry_can_deliver_review_overlay_and_cost():
    r=review()
    assert r["coordinate_status"]=="reflection_invariant"
    d=project_registered_finish_review(r,rates_per_m2={"WT1":"60","IPF2":"25"})
    assert d["status"]=="REVIEW"
    assert len(d["vr_wall_finish_regions"])==2
    assert {p["finish_code"]:p["preview_cost"] for p in d["costing_preview"]}=={
        "WT1":"288.00","IPF2":"120.00"}
    assert d["commercial_publishable"] is False
    assert d["vr_edit_allowed"] is False


def test_equal_area_but_mirrored_geometry_cannot_render_finish():
    r=review(False)
    assert r["coordinate_status"]=="horizontal_orientation_unresolved"
    d=project_registered_finish_review(r)
    assert len(d["costing_preview"])==2
    assert all(p["preview_cost"] is None for p in d["costing_preview"])
    assert d["vr_wall_finish_regions"]==()


def test_malformed_region_batch_abstains_atomically():
    r=review()
    r["sections"]=(r["sections"][0],r["sections"][0])
    assert project_registered_finish_review(r)["status"]=="ABSTAINED"


def test_missing_rate_is_unpriced_and_bad_rate_blocks():
    r=review()
    d=project_registered_finish_review(r,rates_per_m2={"IPF2":25})
    assert {p["finish_code"]:p["preview_cost"] for p in d["costing_preview"]}=={
        "WT1":None,"IPF2":"120.00"}
    assert project_registered_finish_review(r,rates_per_m2={"WT1":-1})["status"]=="ABSTAINED"


def test_geometry_wrong_area_abstains():
    r=review()
    rid=r["region_geometry"][0][0]
    r["region_geometry"]=((rid,box(0,0,1,1).wkb_hex),r["region_geometry"][1])
    assert project_registered_finish_review(r)["status"]=="ABSTAINED"
