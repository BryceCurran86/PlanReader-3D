"""Canonical native outline barrier integration, with no quantity promotion."""
from types import SimpleNamespace as NS
import pytest
from shapely.geometry import box
import pb_next_wall_ring_preview as preview
import pb_source_wall_outline_continuity_shadow as outline
from test_source_wall_outline_continuity_shadow import Sheet, _step_scene, _door_scene


def test_actual_wall_step_reaches_canonical_barrier_inventory():
    sheet=Sheet()
    strips, expected=_step_scene(sheet)
    recovered=preview._recover_native_outline_strips(sheet.rows,strips,(),(),())
    assert [s.path_index for s in recovered]==expected
    assert all(s.polygon.area>0 for s in recovered)


def test_blank_paper_or_single_face_is_not_recovered():
    sheet=Sheet()
    strips,steps=_step_scene(sheet,gap=2.)
    # The other, fully drawn face may survive; the broken face must not.
    assert steps[0] not in {s.path_index for s in preview._recover_native_outline_strips(sheet.rows,strips,(),(),())}
    sheet=Sheet()
    strips,_=_step_scene(sheet,second_face=False)
    assert not preview._recover_native_outline_strips(sheet.rows,strips,(),(),())


def test_existing_exact_swing_is_required_for_frame_recovery(monkeypatch):
    sheet=Sheet()
    walls,door=_door_scene(sheet)
    strips=tuple(NS(polygon=p,native_path_indices=lambda:()) for p in walls.geoms)
    arc=dict(arc=100,leaf=101,centre=(200.,100.),closed_tip=(252.,100.))
    c=NS(kind=preview.KIND_SWING,horizontal=True,band=(100.,106.),gap_interval=(200.,252.),
         native_path_indices=(100,101),wall_path_indices=())
    observed=[]
    original=outline.wall_outline_continuity_pieces
    def recover(*args):
        observed.append(tuple(args[3]))
        return original(*args)
    monkeypatch.setattr(outline,"wall_outline_continuity_pieces",recover)
    assert preview._recover_native_outline_strips(sheet.rows,strips,(arc,),(c,),())
    assert observed[-1]==(door,)
    preview._recover_native_outline_strips(sheet.rows,strips,(arc,),(),())
    assert observed[-1]==()
    c.gap_interval=(200.,260.)
    preview._recover_native_outline_strips(sheet.rows,strips,(arc,),(c,),())
    assert observed[-1]==()


def test_flag_requires_native_stroke_pair_mode():
    with pytest.raises(ValueError,match="native stroke-pair"):
        preview.build_layered_wall_doorway_room_rings([],source_sha256="a"*64,page_index=0,
                                                     wall_outline_continuity=True)


def test_unplaced_swing_requires_two_drawn_frames_and_distinct_hosts():
    sheet=Sheet()
    walls,door=_door_scene(sheet)
    strips=tuple(NS(polygon=p,native_path_indices=lambda i=i:(i,))
                 for i,p in enumerate(sorted(walls.geoms,key=lambda p:p.bounds),start=500))
    arc=dict(arc=100,leaf=101,centre=(200.,100.),closed_tip=(252.,100.))
    kw=dict(source_sha256="a"*64,page_index=0)
    recovered=preview._recover_unplaced_framed_swings(sheet.rows,strips,(arc,),(),(),(),**kw)
    assert len(recovered)==1
    closure, barrier=recovered[0]
    assert closure.gap_interval==(200.,252.)
    assert closure.wall_path_indices==(500,501)
    assert {100,101}.issubset(closure.native_path_indices)
    assert barrier.bounds==(200.,99.4,252.,100.6)
    # A previously closed or ambiguously located leaf never gets another closure.
    assert not preview._recover_unplaced_framed_swings(sheet.rows,strips,(arc,),(),(closure,),((closure.closure_id,barrier),),**kw)
    gap=preview._Gap(True,(100.,106.),199.,253.,(500,),(501,),True)
    assert not preview._recover_unplaced_framed_swings(sheet.rows,strips,(arc,),(gap,),(),(),**kw)
    broken=Sheet()
    _door_scene(broken,low=False)
    assert not preview._recover_unplaced_framed_swings(broken.rows,strips,(arc,),(),(),(),**kw)
    shared=tuple(NS(polygon=s.polygon,native_path_indices=lambda:(500,)) for s in strips)
    assert not preview._recover_unplaced_framed_swings(sheet.rows,shared,(arc,),(),(),(),**kw)


def test_framed_swing_identity_survives_canonical_consumer_and_rejects_changed_host():
    from pb_canonical_source_trace_runtime import _require_opening_identity, CanonicalSourceTraceRouteError
    sheet=Sheet()
    walls,door=_door_scene(sheet)
    strips=tuple(NS(polygon=p,native_path_indices=lambda i=i:(i,))
                 for i,p in enumerate(sorted(walls.geoms,key=lambda p:p.bounds),start=500))
    arc=dict(arc=100,leaf=101,centre=(200.,100.),closed_tip=(252.,100.))
    ((closure,barrier),)=preview._recover_unplaced_framed_swings(sheet.rows,strips,(arc,),(),(),(),source_sha256="a"*64,page_index=0)
    row=dict(trace_opening_id=closure.closure_id,source_sha256="a"*64,page_index=0,kind=closure.kind,
             horizontal=closure.horizontal,bounds_pdf_pts=list(barrier.bounds),native_path_indices=list(closure.native_path_indices),
             native_word_refs=[],wall_path_indices=list(closure.wall_path_indices),frame_host_paths=list(closure.frame_host_paths))
    _require_opening_identity(row)
    with pytest.raises(CanonicalSourceTraceRouteError,match="frame_host_lineage"):
        _require_opening_identity(dict(row,frame_host_paths=[500,502]))
    with pytest.raises(CanonicalSourceTraceRouteError,match="identity_mismatch"):
        _require_opening_identity(dict(row,frame_host_paths=[500,502],wall_path_indices=[500,502]))
    without=dict(row); del without["frame_host_paths"]
    with pytest.raises(CanonicalSourceTraceRouteError,match="identity_mismatch"):
        _require_opening_identity(without)
