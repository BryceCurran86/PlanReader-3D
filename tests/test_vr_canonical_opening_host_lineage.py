from pb_vr_source_plan_scene_builder import SourceWallSegment, SourceOpeningCandidate, _project_openings_onto_walls

def wall(id,z,pid):
    return SourceWallSegment(id,"internal",(0,z),(4,z),.09,(pid,),"Enclosure_WallInternal")

def opening(paths):
    return SourceOpeningCandidate("d","door","internal_swing",(2,.035),.87,True,host_wall_path_ids=paths)

def test_unique_source_witness_overrides_nearer_parallel_wall_only_when_aperture_fits():
    a,b=wall("a",.03,1),wall("b",.08,2)
    diagnostics=[]
    result=_project_openings_onto_walls([a,b],[opening((2,))],wall_height_m=2.7,host_diagnostics_out=diagnostics)
    assert not result["a"] and result["b"][0]["widthM"]==.87
    assert diagnostics[0]["status"]=="unique_canonical_wall_witness"
    assert not diagnostics[0]["measurementAuthorized"]

def test_ambiguous_or_missing_witness_remains_explicitly_provisional():
    a,b=wall("a",.03,1),wall("b",.08,2)
    for ids,status in [((1,2),"ambiguous_canonical_wall_witness"),((3,),"canonical_wall_witness_unresolved"),((),"provisional_geometry_only")]:
        diagnostics=[]
        result=_project_openings_onto_walls([a,b],[opening(ids)],wall_height_m=2.7,host_diagnostics_out=diagnostics)
        assert result["a"] and not result["b"]
        assert diagnostics[0]["status"]==status
