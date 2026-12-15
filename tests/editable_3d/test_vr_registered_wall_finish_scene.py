from dataclasses import replace
from shapely.geometry import box
import pytest

from pb_vr_registered_wall_finish_scene import RegisteredWallFinishSceneReview, attach_registered_finish_reviews
from pb_vr_editor_scene_manifest import compile_editor_scene
from test_vr_editor_command_preview import _fixture


def context():
    principal,ws,_,_=_fixture()
    obj=replace(ws.objects[0],authority_status="firm")
    ws=replace(ws,objects=(obj,))
    scene=compile_editor_scene(ws.scope,ws.objects,
         canonical_object_ids=ws.canonical_object_ids,source_witnesses=ws.source_witnesses)
    s=ws.scope
    shape=box(0,0,4,1.2).difference(box(.5,0,1.3,1.0))
    area=shape.area
    review=dict(document_id=s.document_id,revision_id=s.revision_id,
        source_sha256=s.source_sha256,snapshot_id=s.snapshot_id,
        status="CANDIDATE",reason="registered_wall_finish_sections_net_reconciled",
        physical_face_id="face",physical_wall_id="physical-wall",wall_local_frame_id="frame",
        wall_face_mapping_record_id="map",gross_record_id="gross",net_record_id="net",
        scale_record_id="scale",gross_wall_length_m=4.0,gross_wall_height_m=2.4,
        coordinate_status="reflection_invariant",region_geometry=(("tile",shape.wkb_hex),),
        sections=({"region_id":"tile","finish_code":"WT1","semantic_finish":"tile",
            "gross_area_m2":4.8,"opening_deduction_m2":4.8-area,"net_area_m2":area,
            "source_region":{"face_id":"face","source_sha256":s.source_sha256,
                "definition_id":"def","occurrence_ids":("occ",)}},))
    rec=RegisteredWallFinishSceneReview("canonical-wall-1","face","frame",
        obj.revision_hash,obj.original_geometry_ref,review,True,1,("registered-model-frame",))
    return scene,ws,principal,rec


def test_registered_overlay_delivers_only_review_triangles():
    scene,ws,principal,rec=context()
    result=attach_registered_finish_reviews(scene,workspace=ws,principal=principal,records=(rec,))
    row,=result["sourceWallFinishRegions"]
    assert row["areaM2"]==pytest.approx(4.0)
    assert len(row["localTriangles"])%3==0
    assert row["faceSide"]==1 and row["commercialAuthority"] is False
    assert "wallFinishCostingPreview" not in result
    assert "sourceWallFinishRegions" not in scene


def test_missing_registration_stale_snapshot_or_wrong_wall_size_hides_overlay():
    scene,ws,principal,rec=context()
    for bad in (replace(rec,placement_evidence_ids=()),
                replace(rec,review={**rec.review,"snapshot_id":"stale"}),
                replace(rec,review={**rec.review,"gross_wall_length_m":3.9})):
        result=attach_registered_finish_reviews(scene,workspace=ws,principal=principal,records=(bad,))
        assert "sourceWallFinishRegions" not in result
