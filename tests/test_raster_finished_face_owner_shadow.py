from types import SimpleNamespace as NS

from pb_raster_finished_face_owner_shadow import _band_interval, _link_pairs, _exact_face_cycles
from pb_raster_unchanged_band_segments import RasterFinishedFacePairCandidate


def pair():
    return RasterFinishedFacePairCandidate('horizontal',(0,10,100,20),((0.,10.,100.,10.),(0.,20.,100.,20.)))


def record(wid, *primitives, usable=True):
    return NS(wall_candidate_id=wid, physical_identity=NS(source_primitive_ids=primitives,usable=usable))


def test_exact_source_intervals_match_reverse_and_continuous_members():
    row, = _link_pairs((pair(),),(record('wall','a','b'),),{'a':('o1',(50.,15.,0.,15.)), 'b':('o2',(50.,15.,100.,15.))},dpi=72)
    assert row['unique_full_span_candidate_id']=='wall'
    assert row['source_observation_ids']==('o1','o2')
    assert not row['physical_wall_authenticated']


def test_real_gap_and_nearby_line_do_not_cover_paint():
    row, = _link_pairs((pair(),),(record('wall','a','b'),),{'a':('o1',(0.,15.,49.,15.)), 'b':('o2',(50.,15.,100.,15.))},dpi=72)
    assert not row['fully_supported_candidate_ids']
    assert _band_interval(pair(),(0.,20.,100.,20.),72) is None
    assert _band_interval(pair(),(0.,21.,100.,21.),72) is None
    assert _band_interval(pair(),(0.,15.,100.,16.),72) is None


def test_partial_or_blocked_rival_withholds_unique_owner():
    observations={'a':('o1',(0.,15.,100.,15.)), 'b':('o2',(10.,16.,20.,16.))}
    for rival in (record('other','b'),record('other','b',usable=False)):
        row, = _link_pairs((pair(),),(record('wall','a'),rival),observations,dpi=72)
        assert row['fully_supported_candidate_ids']==('wall',)
        assert row['overlapping_candidate_ids']==('other','wall')
        assert row['unique_full_span_candidate_id'] is None


def test_duplicate_or_mixed_source_candidate_cannot_bind():
    observed={'a':('o1',(0.,15.,100.,15.))}
    for records in ((record('wall','a'),record('wall','a')),(record('wall','a','native'),)):
        row, = _link_pairs((pair(),),records,observed,dpi=72)
        assert row['unique_full_span_candidate_id'] is None
        assert row['blocked_candidate_ids']==('wall',)


def test_exact_face_cycles_never_bridge_gaps_or_claim_exterior():
    edges=((0.,0.,10.,0.),(10.,0.,10.,10.),(10.,10.,0.,10.),(0.,10.,0.,0.))
    rows=tuple(dict(unique_full_span_candidate_id=str(i),face_segments_pdf_pts=(edge,)) for i,edge in enumerate(edges))
    cycle, = _exact_face_cycles(rows)
    assert cycle['area_pdf_pts2']==100.
    assert not cycle['physical_room_authenticated'] and not cycle['exterior_authenticated']
    assert _exact_face_cycles(rows[:-1])==()
    assert _exact_face_cycles((*rows,rows[0]))==()
