from pb_live_corrected_geometry import apply_corrected_topology
from pb_vr_source_plan_scene_builder import ExtractedSourcePlanGeometry, SourceWallSegment
import pytest


def test_review_rebuilds_room_and_preserves_automatic_geometry():
    g=ExtractedSourcePlanGeometry('sha','test.pdf',0,50,.01,(0,0),(4,4),(SourceWallSegment('w','external',(0,0),(4,0),.1),),(),())
    packet={'packet_sha256':'p','review_revision':1,'scope':{'source_sha256':'sha','pdf_page':1},'corrections':[{'correction_id':'wall','category':'internal_wall','native_points_pdf_pts':[(0,0),(0,400)]}]}
    block={'status':'applied','source_sha256':'sha','page_index':0,'packet_sha256':'p','review_revision':1,'measurement_authorized':False,'commercial_publishable':False,'marks':[{'correction_id':'wall','outcome':'applied'}],'rooms':[{'room_id':'r','polygon_pdf_pts':[(0,0),(400,0),(400,400),(0,400)],'exclusion':'included'}]}
    result=apply_corrected_topology(g,block,packet)
    assert len(result.walls)==2 and len(g.walls)==1
    assert result.walls[-1].thickness_m==0
    assert result.rooms[0].area_m2==16 and not g.rooms
    assert result.trace_summary['user_assisted_review']
    with pytest.raises(ValueError): apply_corrected_topology(g,dict(block,page_index=1),packet)
