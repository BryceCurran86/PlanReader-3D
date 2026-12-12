from pb_vr_source_plan_scene_builder import SourceWallSegment,consolidate_wall_segments

def wall(id,a,b,t=.07):
    return SourceWallSegment(str(id),"internal",a,b,t,(id,),"Enclosure_WallInternal")

def test_native_parallel_bodies_with_clear_separation_are_not_collapsed():
    a=wall(1,(0,0),(3,0));b=wall(2,(0,.075),(3,.075))
    got=consolidate_wall_segments([a,b])
    assert len(got)==2
    assert {w.native_path_ids for w in got}=={(1,),(2,)}

def test_native_overlapping_bodies_and_collinear_end_fragments_still_merge():
    a=wall(1,(0,0),(2,0));b=wall(2,(0,.025),(2,.025));c=wall(3,(2.002,0),(4,0))
    got=consolidate_wall_segments([a,b,c])
    assert len(got)==1 and got[0].native_path_ids==(1,2,3)
