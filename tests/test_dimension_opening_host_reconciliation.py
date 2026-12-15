from dataclasses import replace
from pb_opening_host_frame_authority import OpeningHostFrameEvidence, OpeningHostFrameSelector
from pb_dimension_wall_position_correction import WallPosition
from pb_dimension_room_junction_reconstruction import Reconstruction
from pb_dimension_opening_host_reconciliation import reconcile_opening_frames

SCOPE=("doc","rev","sha","snapshot","page","scope")


def fixture():
    wall=WallPosition("wall","x",1000,1090,"physical")
    frame=OpeningHostFrameEvidence(
        selector=OpeningHostFrameSelector(*SCOPE,"door"),
        record_id="frame",opening_identity_id="door",host_binding_record_id="binding",
        host_wall_id="wall",whole_wall_frame_id="whole",
        whole_wall_candidate_ids=("wall",),source_observation_ids=("source",),
        origin_pt=(100,0),axis_unit=(0,1),normal_unit=(1,0),
        u0_pt=20,u1_pt=107,wall_thickness_pt=9,whole_wall_length_pt=200)
    return wall,frame,Reconstruction("CANDIDATE","review",{},{"wall":(1010,1100)})


def test_opening_translation_preserves_width_thickness_and_offset():
    wall,frame,geometry=fixture()
    result=reconcile_opening_frames([frame],[wall],geometry,mm_per_pt=10,
                                    expected_scope=SCOPE,expected_opening_ids=("door",))
    assert result["door"].origin_pt==(101,0)
    assert result["door"].u1_pt-result["door"].u0_pt==87
    assert result["door"].wall_thickness_pt==9
    assert frame.origin_pt==(100,0)


def test_missing_opening_or_wrong_revision_abstains():
    wall,frame,geometry=fixture()
    for frames,scope,ids in [
        ([frame],SCOPE,("door","window")),
        ([frame],("doc","other",*SCOPE[2:]),("door",)),
        ([replace(frame,whole_wall_candidate_ids=("unknown",))],SCOPE,("door",)),
    ]:
        assert reconcile_opening_frames(frames,[wall],geometry,mm_per_pt=10,
                                        expected_scope=scope,expected_opening_ids=ids) is None


def test_split_host_disagreeing_translations_abstain():
    wall,frame,geometry=fixture()
    second=replace(wall,wall_id="other")
    frame=replace(frame,whole_wall_candidate_ids=("wall","other"))
    geometry=replace(geometry,wall_positions_mm={"wall":(1010,1100),"other":(1000,1090)})
    assert reconcile_opening_frames([frame],[wall,second],geometry,mm_per_pt=10,
                                    expected_scope=SCOPE,expected_opening_ids=("door",)) is None
