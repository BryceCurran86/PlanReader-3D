from types import SimpleNamespace
from shapely.geometry import box
import pb_source_historical_wall_recovery_review as review


def test_review_keeps_native_lineage_and_separates_speculative_jamb_support(monkeypatch):
    rows = [{} for _ in range(9)]
    def strip(*ids):
        return SimpleNamespace(native_path_indices=lambda: ids, polygon=box(0,0,10,2))
    pair, merged, a, b = strip(1,2), strip(3,4), strip(5,6), strip(7,8)
    monkeypatch.setattr(review, "_clip_drawing_items", lambda r,v:r)
    monkeypatch.setattr(review, "_entry_primitive_count", lambda r:9)
    monkeypatch.setattr(review, "collect_source_black_segmented_door_swings", lambda r:())
    monkeypatch.setattr(review, "_collect_stroke_pair_strips", lambda r:[pair])
    monkeypatch.setattr(review, "_collect_merged_collinear_dark_face_strips", lambda r:[merged])
    monkeypatch.setattr(review, "recover_source_painted_body_strips", lambda r:[])
    monkeypatch.setattr(review, "_collect_door_jamb_return_strips",
                        lambda r,w,hosts: [a,b] if len(hosts)==2 else [a])
    out=review.review_scoped_historical_wall_candidates(rows,viewport=(0,0,20,20))
    assert out["merged_face_candidates"][0]["native_path_indices"] == [3,4]
    assert out["independent_paired_jamb_candidate_count"] == 1
    assert [r["independent_paired_jamb_support"] for r in out["door_jamb_candidates"]] == [True,False]
    assert all(not r["physical_wall_authenticated"] and not r["measurement_authorized"]
               for r in out["merged_face_candidates"]+out["door_jamb_candidates"])


def test_review_cap_and_original_digest_fail_closed(monkeypatch):
    monkeypatch.setattr(review, "_entry_primitive_count", lambda r:20001)
    assert review.review_scoped_historical_wall_candidates([],viewport=(0,0,20,20)) is None
    result=review.recover_historical_wall_candidate_review(b"x", [],source_sha256="a"*64,page_index=0)
    assert result["status"] == "ABSTAINED"
    assert not result["applies_to_canonical_barriers"]


def test_paired_jamb_recovery_never_uses_merged_face_hosts(monkeypatch):
    rows = [{}]
    witness = {"native_source_path_indices": ()}
    monkeypatch.setattr(review, "collect_source_black_segmented_door_swings", lambda r:(witness,))
    monkeypatch.setattr(review, "_collect_stroke_pair_strips", lambda r:["pair"])
    monkeypatch.setattr(review, "_collect_door_jamb_return_strips",
                        lambda r,w,hosts: list(hosts))
    assert review.source_paired_jamb_returns(rows) == ["pair"]


def test_gap_side_proof_is_separate_from_historical_unsided_inventory():
    from pb_next_wall_ring_preview import _Strip, _gaps
    from shapely.ops import unary_union
    left = _Strip(5,0,0,20,3,box(0,0,20,3))
    right = _Strip(9,30,0,50,3,box(30,0,50,3))
    walls = [left,right]
    union=unary_union([s.polygon for s in walls])
    gaps=_gaps(walls,union,box(-1,-1,51,4))
    target=next(g for g in gaps if g.collinear)
    assert target.source_left_run_path_indices == (5,)
    assert target.source_right_run_path_indices == (9,)
    assert target.left_path_indices == (5,9)
    assert target.right_path_indices == ()


def test_labelled_dark_painted_recovery_keeps_named_rooms_and_rejects_legend_pockets():
    from types import SimpleNamespace as NS
    from dataclasses import dataclass
    from pb_migration_contracts import EvidenceResolutionStatus
    import pb_source_historical_wall_recovery_review as review

    @dataclass(frozen=True)
    class Ring:
        record_id: str
        status: object
        polygon_pdf_pts: tuple
        interior_hole_rings_pdf_pts: tuple = ()
        bounding_closure_ids: tuple = ()

    before = NS(rings=(), closures=(NS(closure_id="keep"),))
    office = Ring(
        "office",
        NS(value="candidate"),
        ((2, 2), (20, 2), (20, 20), (2, 20)),
        bounding_closure_ids=("keep", "door"),
    )
    legend = Ring(
        "legend",
        NS(value="candidate"),
        ((80, 80), (95, 80), (95, 95), (80, 95)),
        bounding_closure_ids=("keep",),
    )
    dark = NS(
        rings=(office, legend),
        closures=(NS(closure_id="keep"), NS(closure_id="door")),
        wall_strip_count=2,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
    )
    words = [(5, 5, 10, 8, "OFFICE", 0, 0, 0)]
    recovered, why = review.labelled_dark_painted_room_recovery(
        before, dark, viewport=(0, 0, 30, 30), source_words=words
    )
    assert recovered is not None, why
    assert why == "labelled_dark_painted_rooms_recovered_for_review"
    assert [r.record_id for r in recovered.rings] == ["office"]
    assert {c.closure_id for c in recovered.closures} == {"keep", "door"}
    # Legend pocket outside the labelled filter must not be required for acceptance.
    assert "legend" not in {r.record_id for r in recovered.rings}
    none, reason = review.labelled_dark_painted_room_recovery(
        before, dark, viewport=(0, 0, 30, 30), source_words=[]
    )
    assert none is None and reason == "original_room_label_inventory_empty"
    # Independent Next closure ids are retained additively when Next had no rooms.
    before_next = NS(rings=(), closures=(NS(closure_id="next-only"),))
    recovered2, why2 = review.labelled_dark_painted_room_recovery(
        before_next, dark, viewport=(0, 0, 30, 30), source_words=words
    )
    assert recovered2 is not None, why2
    assert {c.closure_id for c in recovered2.closures} >= {"next-only", "keep", "door"}


def test_retry_retains_baseline_and_refuses_unlabelled_new_room():
    from types import SimpleNamespace as NS
    def state(strips=(),rooms=(),closures=()):
        return NS(strips=dict.fromkeys(strips),fills={},closures=dict.fromkeys(closures)), NS(
            rings=rooms,closures=[NS(closure_id=c) for c in closures])
    old,before=state(("old",))
    rec,after=state(("old","new"))
    kw=dict(viewport=(0,0,30,30),source_words=[])
    assert review.accepts_paired_jamb_retry(before,after,old,rec,**kw)
    removed,missing=state(("new",))
    assert not review.accepts_paired_jamb_retry(before,missing,old,removed,**kw)
    room=NS(record_id="r",status=NS(value="candidate"),
            polygon_pdf_pts=((2,2),(20,2),(20,20),(2,20)),interior_hole_rings_pdf_pts=())
    rec,after=state(("old","new"),(room,))
    assert not review.accepts_paired_jamb_retry(before,after,old,rec,**kw)
    kw["source_words"]=[(5,5,10,8,"OFFICE",0,0,0)]
    assert review.accepts_paired_jamb_retry(before,after,old,rec,**kw)


def test_double_outline_junction_recovers_native_core_not_hatch_or_fixture():
    from fitz import Point
    def line(a,b):
        return {"color":(0.,0.,0.),"fill":None,"width":.48,
                "items":[("l",Point(*a),Point(*b))],"dashes":"[] 0","layer":""}
    rows=[line((x,10),(x,80)) for x in (10.,10.48,16.,16.48)]
    returns=[line((0,10),(10,10)),line((0,80),(10,80)),
             line((16.48,10),(30,10)),line((16.48,80),(30,80))]
    assert not review.recover_double_outline_junction_bands(rows)
    assert not review.recover_double_outline_junction_bands(rows+returns[:-1])
    bands=review.recover_double_outline_junction_bands(rows+returns)
    assert len(bands)==1
    assert bands[0].polygon.bounds==(10.,10.,16.48,80.)
    assert bands[0].native_path_indices()==tuple(range(8))
    dashed=[dict(r,dashes="[3 2] 0") for r in rows]
    assert not review.recover_double_outline_junction_bands(dashed+returns)
    # A third inner face is ambiguous, not a licence to choose the widest.
    assert not review.recover_double_outline_junction_bands(
        rows+returns+[line((13,10),(13,80))])

def test_painted_body_adapter_requires_original_visible_owned_paths(monkeypatch):
    from pb_bounded_wall_equivalence_shadow import SourceWallBody
    import pb_stacked_band_wall_body_shadow as painted
    body=SourceWallBody(True,(10.,50.),(20.,26.),frozenset({0,1,2}),painted=True)
    rows=[{"items":(("re",None),),"layer":""} for _ in range(3)]
    monkeypatch.setattr(painted,"stacked_band_wall_bodies",lambda r:(body,))
    strips=review.recover_source_painted_body_strips(rows)
    assert len(strips)==1
    assert strips[0].polygon.bounds==(10.,20.,50.,26.)
    assert strips[0].native_path_indices()==(0,1,2)
    assert not review.recover_source_painted_body_strips(rows[:2])
    assert not review.recover_source_painted_body_strips(rows[:2]+[{"items":()}])
    assert not review.recover_source_painted_body_strips(rows[:2]+[dict(rows[2],layer="furniture")])
    monkeypatch.setattr(painted,"stacked_band_wall_bodies",lambda r:(
        SourceWallBody(True,(10.,50.),(20.,26.),frozenset({0,1,2}),painted=False),))
    assert not review.recover_source_painted_body_strips(rows)


def test_painted_retry_requires_bounded_independent_host_mode():
    import pytest
    from pb_next_wall_ring_preview import build_layered_wall_doorway_room_rings
    with pytest.raises(ValueError,match="painted body recovery"):
        build_layered_wall_doorway_room_rings([],source_sha256="a"*64,
            page_index=0,stroke_pair_wall_faces=True,source_painted_body_recovery=True)


def test_historical_barrier_handoff_retains_exact_composite_and_island_paths():
    from pb_layered_wall_doorway_room_ring_shadow import _Strip
    from pb_user_assisted_review_topology import BarrierRecorder, _piece_key
    from pb_new_source_trace_preview import _canonical_source_trace_model
    from pb_new_exterior_wall_preflight import SourceNativeOuterWallAttempt
    from pb_canonical_source_trace_runtime import validate_canonical_source_trace_model

    # Two actual boundary styles: a paired face at the shell, and opaque
    # painted island. Preserve the original coordinates and all path IDs.
    shell = _Strip(2, 0, 0, 5, 30, box(0, 0, 5, 30), path_indices=(2, 3))
    island = _Strip(7, 10, 10, 15, 15, box(10, 10, 15, 15), path_indices=(7, 8))
    unrelated = _Strip(99, 60, 60, 65, 65, box(60, 60, 65, 65))
    old_poly = box(35, 35, 40, 40)
    old = BarrierRecorder(strips={_piece_key(1, old_poly): old_poly})
    ring = SimpleNamespace(
        status=SimpleNamespace(value="candidate"),
        polygon_pdf_pts=((5, 5), (30, 5), (30, 30), (5, 30)),
        interior_hole_rings_pdf_pts=(((10, 10), (15, 10), (15, 15), (10, 15)),),
        bounding_wall_path_indices=(2, 3, 7, 8),
        edge_owner_ids=(("layered_wall_strip:2",),) * 3 + (("layered_wall_fill:9",),),
    )
    result = SimpleNamespace(rings=(ring,))
    black_fill = box(30, 5, 35, 30)
    merged = review.retain_recovered_room_barriers(
        old, result, (shell, island, unrelated), ((9, black_fill), (100, unrelated.polygon)))
    assert merged is not None
    assert merged.strips[_piece_key(1, old_poly)].equals(old_poly)
    assert merged.strips[_piece_key(2, shell.polygon)].equals(shell.polygon)
    assert merged.recovered_strip_paths[_piece_key(2, shell.polygon)] == (2, 3)
    assert merged.recovered_strip_paths[_piece_key(7, island.polygon)] == (7, 8)
    assert merged.fills == {_piece_key(9, black_fill): black_fill}
    assert all(k[0] != 99 for k in merged.strips)
    assert len(old.strips) == 1 and not old.recovered_strip_paths and not old.fills

    # Exercise the production canonical serialization, including the
    # existing ID validator, instead of a second model/quantity issuer.
    source_sha = "a" * 64
    frame = dict(rotation=0, native_width=100., native_height=100.,
                 display_width=100., display_height=100.,
                 coordinate_space="native_page_user_space", schema_version="1.0.0")
    model = _canonical_source_trace_model(
        source_sha256=source_sha, page_index=0, native_frame=frame,
        outer_wall=SourceNativeOuterWallAttempt("ABSTAINED", "unresolved"),
        result=SimpleNamespace(rings=(), closures=()), recorder=merged)
    validated = validate_canonical_source_trace_model(
        model, source_sha256=source_sha, page_index=0)
    assert {tuple(w["native_path_indices"]) for w in validated["walls"]} == {
        (1,), (2, 3), (7, 8), (9,)}
    assert all(not w["physical_wall_authenticated"] and not w["commercial_publishable"]
               for w in validated["walls"])


def test_historical_barrier_handoff_abstains_on_missing_owner_or_collision():
    from pb_layered_wall_doorway_room_ring_shadow import _Strip
    from pb_user_assisted_review_topology import BarrierRecorder, _piece_key
    from shapely.geometry import Polygon
    strip = _Strip(2, 0, 0, 5, 30, box(0, 0, 5, 30), path_indices=(2, 3))
    ring = SimpleNamespace(
        status=SimpleNamespace(value="candidate"),
        polygon_pdf_pts=((5, 5), (30, 5), (30, 30), (5, 30)),
        interior_hole_rings_pdf_pts=(), bounding_wall_path_indices=(2, 3, 10),
        edge_owner_ids=(("layered_wall_strip:2",),) * 4,
    )
    result = SimpleNamespace(rings=(ring,))
    assert review.retain_recovered_room_barriers(BarrierRecorder(), result, (strip,), ()) is None
    ring.bounding_wall_path_indices = (2, 3)
    # Same primary path and bounding box; a different native shape is not a
    # licence to overwrite a previous hypothesis.
    triangle = Polygon([(0, 0), (5, 30), (0, 30)])
    old = BarrierRecorder(strips={_piece_key(2, triangle): triangle})
    assert review.retain_recovered_room_barriers(old, result, (strip,), ()) is None
    assert old.strips[_piece_key(2, triangle)].equals(triangle)


def test_additive_dark_room_retry_retains_prior_native_room_and_closures():
    from types import SimpleNamespace as NS
    from pb_layered_wall_doorway_room_ring_shadow import LayeredDoorwayClosure

    def room(rid, x, closure):
        return NS(record_id=rid, status=NS(value="candidate"),
                  polygon_pdf_pts=((x, 5), (x+15, 5), (x+15, 20), (x, 20)),
                  interior_hole_rings_pdf_pts=(), bounding_closure_ids=(closure,))

    first, second = room("existing", 5, "a"), room("new", 30, "b")
    a = LayeredDoorwayClosure("a", "swing", True, (4., 5.), (8., 12.), (1,), (2,))
    b = LayeredDoorwayClosure("b", "swing", True, (4., 5.), (33., 37.), (3,), (4,))
    before = NS(rings=(first,), closures=(a,))
    dark = NS(rings=(second,), closures=(b,))
    labels = [(8, 8, 15, 11, "OFFICE", 0, 0, 0),
              (33, 8, 41, 11, "LAUNDRY", 1, 0, 0)]
    kw = dict(viewport=(0, 0, 60, 30), source_words=labels)
    assert review.needs_labelled_dark_room_retry(before, **kw)
    result, why = review.labelled_dark_painted_room_recovery(before, dark, **kw)
    assert result is not None, why
    assert result.rings[0] is first and result.rings[1] is second
    assert any(c is a for c in result.closures)
    assert any(c is b for c in result.closures)
    assert not review.needs_labelled_dark_room_retry(result, **kw)
    assert not review.needs_labelled_dark_room_retry(
        before, viewport=kw["viewport"], source_words=labels[:1])
    assert not review.needs_labelled_dark_room_retry(
        before, viewport=(0, 0, 25, 30), source_words=labels)


def test_additive_dark_recovery_rejects_overlap_and_conflicting_closure():
    from types import SimpleNamespace as NS
    from pb_layered_wall_doorway_room_ring_shadow import LayeredDoorwayClosure

    def room(rid, x, closure):
        return NS(record_id=rid, status=NS(value="candidate"),
                  polygon_pdf_pts=((x, 5), (x+20, 5), (x+20, 20), (x, 20)),
                  interior_hole_rings_pdf_pts=(), bounding_closure_ids=(closure,))

    a = LayeredDoorwayClosure("a", "swing", True, (4., 5.), (8., 12.), (1,), (2,))
    b = LayeredDoorwayClosure("b", "swing", True, (4., 5.), (8., 12.), (3,), (4,))
    original = room("original", 5, "a")
    prior = NS(rings=(original,), closures=(a,))
    labels = [(10, 8, 15, 11, "OFFICE", 0, 0, 0),
              (32, 8, 38, 11, "LAUNDRY", 1, 0, 0)]
    kw = dict(viewport=(0, 0, 60, 30), source_words=labels)
    collision = room("overlap", 15, "b")
    for order in ((collision, original), (original, collision)):
        assert review.labelled_dark_painted_room_recovery(
            prior, NS(rings=order, closures=(a,b)), **kw
        )[0] is None
    separate = room("separate", 30, "b")
    assert review.labelled_dark_painted_room_recovery(
        prior, NS(rings=(separate,), closures=(b,)), **kw
    )[0] is None
    changed = LayeredDoorwayClosure("a", "swing", True, (4., 5.), (33., 37.), (3,), (4,))
    assert review.labelled_dark_painted_room_recovery(
        prior, NS(rings=(room("other", 30, "a"),), closures=(changed,)), **kw
    )[0] is None


def test_prior_room_barrier_recorder_is_not_replaced_by_dark_producer():
    from types import SimpleNamespace as NS
    from pb_user_assisted_review_topology import BarrierRecorder, _piece_key
    from pb_layered_wall_doorway_room_ring_shadow import _Strip
    prior_poly = box(0, 0, 5, 20)
    prior = BarrierRecorder(strips={_piece_key(1, prior_poly): prior_poly})
    old_room = NS(record_id="retained", status=NS(value="candidate"))
    strip = _Strip(2, 30, 0, 35, 20, box(30, 0, 35, 20), path_indices=(2, 3))
    new_room = NS(record_id="added", status=NS(value="candidate"),
                  polygon_pdf_pts=((35, 5), (50, 5), (50, 15), (35, 15)),
                  interior_hole_rings_pdf_pts=(), bounding_wall_path_indices=(2, 3),
                  edge_owner_ids=(("layered_wall_strip:2",),))
    result = NS(rings=(old_room, new_room))
    merged = review.retain_recovered_room_barriers(
        prior, result, (strip,), (), prior_room_ids=("retained",),
    )
    assert merged is not None
    assert merged.strips[_piece_key(1, prior_poly)].equals(prior_poly)
    assert merged.recovered_strip_paths[_piece_key(2, strip.polygon)] == (2, 3)
    assert len(prior.strips) == 1
    assert review.retain_recovered_room_barriers(
        prior, result, (), (), prior_room_ids=("retained",),
    ) is None


def test_historical_recovery_outer_trigger_does_not_suppress_partial_rooms():
    from types import SimpleNamespace as NS
    room = NS(record_id="existing", status=NS(value="candidate"),
              polygon_pdf_pts=((5, 5), (20, 5), (20, 20), (5, 20)),
              interior_hole_rings_pdf_pts=())
    result = NS(rings=(room,))
    labels = [(8, 8, 15, 11, "OFFICE", 0, 0, 0),
              (33, 8, 41, 11, "LAUNDRY", 1, 0, 0)]
    assert review.needs_historical_wall_retry(
        result, viewports=((0, 0, 60, 30),), source_words=labels)
    assert not review.needs_historical_wall_retry(
        result, viewports=((0, 0, 25, 30),), source_words=labels)
    assert not review.needs_historical_wall_retry(
        result, viewports=(), source_words=labels)
    assert not review.needs_historical_wall_retry(
        result, viewports=((0, 0, 60, 30),), source_words=labels[:1])
    assert review.needs_historical_wall_retry(
        NS(rings=()), viewports=(), source_words=[])


def test_dimension_gap_triggers_only_independent_native_review():
    from types import SimpleNamespace as NS
    line = NS(line_id="ref", status="FACE_BOUND", bound_strip_keys=("a", "b"))
    gap = dict(status="OPEN_GAP_ON_REFERENCE_LINE", reference_line_id="ref",
               closed_here=False, physical_wall_authenticated=False, gap_mm=800.,
               ring_record_ids=["room"], strip_keys_either_side=[["a"], ["b"]])
    stage = NS(status="CANDIDATE", reference_lines=[line], boundary_gaps=[gap])
    assert review.dimension_gap_requests_native_review(stage)
    for changes in (dict(closed_here=True), dict(reference_line_id="foreign"),
                    dict(ring_record_ids=[]), dict(strip_keys_either_side=[["a"], ["a"]])):
        assert not review.dimension_gap_requests_native_review(
            NS(status="CANDIDATE", reference_lines=[line],
               boundary_gaps=[dict(gap, **changes)]))
    line.status = "PROJECTED_UNAUTHENTICATED"
    assert not review.dimension_gap_requests_native_review(stage)
    assert not review.dimension_gap_requests_native_review(None)


def test_hash_recovery_splits_joined_room_only_with_native_wall_and_complete_partition():
    from types import SimpleNamespace as NS
    def room(key, bounds):
        return NS(record_id=key, status=NS(value="candidate"),
                  polygon_pdf_pts=tuple(box(*bounds).exterior.coords)[:-1],
                  interior_hole_rings_pdf_pts=())
    def result(*rooms):
        return NS(rings=rooms, closures=[])
    def recorder(**strips):
        return NS(strips=strips, fills={}, closures={})
    original = recorder(a=box(9, -5, 11, 0), b=box(9, 20, 11, 25))
    retry = recorder(**original.strips, recovered=box(9, 0, 11, 20))
    before = result(room("joined", (0, 0, 20, 20)),
                    room("unrelated", (22, 0, 30, 20)))
    after = result(room("left", (0, 0, 9, 20)), room("right", (11, 0, 20, 20)),
                   before.rings[1])
    line = NS(line_id="ref", status="FACE_BOUND", bound_strip_keys=("a", "b"))
    gap = dict(status="OPEN_GAP_ON_REFERENCE_LINE", reference_line_id="ref",
               closed_here=False, physical_wall_authenticated=False, gap_mm=700.,
               ring_record_ids=["joined"], strip_keys_either_side=[["a"], ["b"]],
               start=(9, 0), end=(9, 20))
    stage = NS(status="CANDIDATE", reference_lines=[line], boundary_gaps=[gap])
    kw = dict(viewport=(-1, -1, 31, 21), dimension_stage=stage,
              source_words=[(2, 2, 5, 5, "OFFICE", 0, 0, 0),
                            (13, 2, 16, 5, "KITCHEN", 1, 0, 0)])
    assert not review.accepts_paired_jamb_retry(before, after, original, retry,
                    viewport=kw["viewport"], source_words=kw["source_words"])
    assert review.accepts_dimension_gap_split(before, after, original, retry, **kw)
    assert not review.accepts_dimension_gap_split(before, after, original, original, **kw)
    short = recorder(**original.strips, recovered=box(9, 0, 11, 8))
    assert not review.accepts_dimension_gap_split(before, after, original, short, **kw)
    assert not review.accepts_dimension_gap_split(before, result(*after.rings[:2]),
                                                    original, retry, **kw)
    lost = result(after.rings[0], room("right", (12, 0, 20, 20)), after.rings[2])
    assert not review.accepts_dimension_gap_split(before, lost, original, retry, **kw)
    line.status = "PROJECTED_UNAUTHENTICATED"
    assert not review.accepts_dimension_gap_split(before, after, original, retry, **kw)
